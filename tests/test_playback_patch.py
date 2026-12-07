import tempfile
import unittest
from pathlib import Path
from PyQt6.QtCore import QUrl,QMetaObject,Q_ARG
from PyQt6.QtWidgets import QApplication
from PyQt6.QtQml import QQmlEngine,QQmlComponent
from PyQt6.QtTest import QTest
from plasmapaper.playback_patch import LOADER,patch,FIRST_FRAME_HANDLER


class PlaybackPatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_switch_waits_for_destruction_and_only_mounts_latest_request(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'Backend.qml').write_text('''import QtQuick
Item {
 property string tag
 property string source
 function pause() { parent.trace.push("pause:"+tag); }
 Component.onCompleted: parent.trace.push("create:"+tag)
 Component.onDestruction: if(parent) parent.trace.push("destroy:"+tag)
}''')
            main=root/'Main.qml'
            main.write_text('''import QtQuick
Item {
 id: background
 property string wallpaperPath: "source"
 property bool plasmapaperFirstFrame: false
 property var events: []
 property string lastSource: backendLoader.item ? backendLoader.item.source : ""
 function autoPause() { events.push("play"); }
 function choose(tag) { wallpaperPath="source:"+tag; backendLoader.load("Backend.qml",{tag:tag}); }
 Item {
 id: backendLoader
 property var item: null
 property var trace: background.events
 property real _fadeOpacity: 1
 signal loaded()
 function loadInfoShow(message) { background.events.push("error:"+message); }
'''+LOADER+'\n}\n}')
            engine=QQmlEngine();component=QQmlComponent(engine,QUrl.fromLocalFile(str(main)))
            obj=component.create();self.assertIsNotNone(obj,[e.toString() for e in component.errors()])
            QMetaObject.invokeMethod(obj,'choose',Q_ARG('QVariant','a'));QTest.qWait(30)
            QMetaObject.invokeMethod(obj,'choose',Q_ARG('QVariant','b'))
            QMetaObject.invokeMethod(obj,'choose',Q_ARG('QVariant','c'));QTest.qWait(30)
            events=obj.property('events').toVariant()
            self.assertIn('create:a',events);self.assertNotIn('create:b',events)
            self.assertLess(events.index('destroy:a'),events.index('create:c'))
            self.assertEqual(events.count('create:c'),1)
            self.assertEqual(obj.property('lastSource'),'source:c')
            self.assertFalse(any(s.startswith('error:') for s in events),events)
            obj.deleteLater();QTest.qWait(1)

    def test_patch_is_idempotent_and_removes_forced_pause(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'contents/ui').mkdir(parents=True);(root/'contents/config').mkdir()
            main=root/'contents/ui/main.qml'
            main.write_text('''        function load(url, properties) { this.item.destroy(100); }
        function loadInfoShow(info) {}
        backendLoader.load(qmlsource, properties);
        backendLoader.item.source = background.wallpaperPath;
        sourceCallback();
        lauchPauseTimer.start();
    signal sig_backendFirstFrame(string backname)
''')
            config=root/'contents/config/main.xml';config.write_text('<kcfg>\n  <group name="General">\n  </group>\n</kcfg>')
            self.assertTrue(patch(root));self.assertFalse(patch(root))
            self.assertNotIn('lauchPauseTimer.start()',main.read_text())
            self.assertIn('previous.Component.destruction.connect',main.read_text())
            self.assertIn('PlasmaPaperPreview',config.read_text())

    def test_repairs_previous_release_and_preserves_existing_handler(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'contents/ui').mkdir(parents=True)
            main=root/'contents/ui/main.qml'
            main.write_text('''import QtQuick
Item {
    id: background
    property int plasmapaperGeneration: 0
    property bool plasmapaperFirstFrame: false
    property bool existingHandlerCalled: false
    property bool playbackStarted: false
    function autoPause() { playbackStarted = true; }
'''+FIRST_FRAME_HANDLER+'''
    signal sig_backendFirstFrame(string backname)
    onSig_backendFirstFrame: (backname) => { existingHandlerCalled = true; }
}''')
            self.assertTrue(patch(root));self.assertFalse(patch(root))
            engine=QQmlEngine();component=QQmlComponent(engine,QUrl.fromLocalFile(str(main)))
            obj=component.create()
            self.assertIsNotNone(obj,[e.toString() for e in component.errors()])
            self.assertFalse(obj.property('plasmapaperFirstFrame'))
            QMetaObject.invokeMethod(obj,'sig_backendFirstFrame',Q_ARG(str,'scene'))
            self.assertTrue(obj.property('plasmapaperFirstFrame'))
            self.assertTrue(obj.property('existingHandlerCalled'))
            self.assertTrue(obj.property('playbackStarted'))
            obj.deleteLater();QTest.qWait(1)
