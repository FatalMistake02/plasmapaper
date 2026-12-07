import tempfile
import unittest
from pathlib import Path
from PyQt6.QtCore import QUrl,QMetaObject,Q_ARG
from PyQt6.QtWidgets import QApplication
from PyQt6.QtQml import QQmlEngine,QQmlComponent
from PyQt6.QtTest import QTest
from PyQt6.QtQuick import QQuickView
from PyQt6.QtGui import QImage,QColor
from plasmapaper.playback_patch import LOADER,patch,FIRST_FRAME_HANDLER,isolate_scene_player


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

    def test_loading_image_stays_above_new_player_until_first_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'contents/ui').mkdir(parents=True)
            preview=QImage(32,32,QImage.Format.Format_ARGB32);preview.fill(QColor('red'))
            preview.save(str(root/'preview.png'))
            main=root/'contents/ui/main.qml'
            main.write_text('''import QtQuick
Item {
    id: background
    width: 32; height: 32
    property int plasmapaperGeneration: 0
    readonly property int plasmapaperPlaybackRevision: 2
    property bool plasmapaperFirstFrame: false
    property string nowBackend: "scene"
    property bool reducedMotion: false
    property var wallpaper: ({configuration: {PlasmaPaperPreview: "'''+(root/'preview.png').as_uri()+'''"}})
    function autoPause() {}
    Connections {
        target: background
        function onSig_backendFirstFrame(backname) {
            background.plasmapaperFirstFrame = true;
        }
    }
    Image {
        anchors.fill: parent
        source: wallpaper.configuration.PlasmaPaperPreview
        fillMode: Image.Stretch
        visible: !background.plasmapaperFirstFrame
        cache: true
    }
    Rectangle { anchors.fill: parent; color: background.plasmapaperFirstFrame ? "green" : "black" }
    signal sig_backendFirstFrame(string backname)
}''')
            self.assertTrue(patch(root));self.assertFalse(patch(root))
            view=QQuickView();view.setSource(QUrl.fromLocalFile(str(main)))
            self.assertEqual(view.status(),QQuickView.Status.Ready,[e.toString() for e in view.errors()])
            view.show();QTest.qWait(60)
            image=view.grabWindow();self.assertFalse(image.isNull())
            self.assertEqual(image.pixelColor(16,16).name(),'#ff0000')
            QMetaObject.invokeMethod(view.rootObject(),'sig_backendFirstFrame',Q_ARG(str,'scene'))
            QTest.qWait(120)
            middle=view.grabWindow().pixelColor(16,16)
            self.assertGreater(middle.red(),0)
            self.assertGreater(middle.green(),0)
            QTest.qWait(260)
            self.assertEqual(view.grabWindow().pixelColor(16,16).name(),'#008000')
            view.rootObject().setProperty('plasmapaperFirstFrame',False)
            view.rootObject().setProperty('nowBackend','InfoShow')
            QTest.qWait(60)
            self.assertEqual(view.grabWindow().pixelColor(16,16).name(),'#000000')
            view.close();view.deleteLater();QTest.qWait(1)

    def test_scene_switch_replaces_previous_player(self):
        branch='''        if(type_changed || (path_changed && type !== "scene") || !backendLoader.item || is_infobackend || !source || web_wid_changed) {
            loadBackend();
        } else if(path_changed) {
            background.plasmapaperFirstFrame = false;
            backendLoader.item.source = path;
        }
        backendWorkshopId = wid;'''
        branch=isolate_scene_player(branch)
        with tempfile.TemporaryDirectory() as directory:
            main=Path(directory)/'main.qml'
            main.write_text('''import QtQuick
Item {
 id: background
 property bool plasmapaperFirstFrame: true
 property int loads: 0
 property string result: ""
 property string backendWorkshopId
 function loadBackend() { loads++; }
 Item { id: backendLoader; property var item: ({source: "old"}) }
 function choose(type) {
  const type_changed=false, path_changed=true, is_infobackend=false;
  const source="ready", web_wid_changed=false, path="new", wid="new-id";
'''+branch+'''
  result=backendLoader.item.source;
 }
}''')
            engine=QQmlEngine();component=QQmlComponent(engine,QUrl.fromLocalFile(str(main)))
            obj=component.create()
            self.assertIsNotNone(obj,[e.toString() for e in component.errors()])
            QMetaObject.invokeMethod(obj,'choose',Q_ARG('QVariant','scene'))
            self.assertEqual(obj.property('loads'),1)
            self.assertEqual(obj.property('result'),'old')
            QMetaObject.invokeMethod(obj,'choose',Q_ARG('QVariant','web'))
            self.assertEqual(obj.property('loads'),2)
            obj.deleteLater();QTest.qWait(1)
