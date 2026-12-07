from pathlib import Path
import re

FIRST_FRAME_HANDLER = """    onSig_backendFirstFrame: {
        plasmapaperFirstFrame = true;
        background.autoPause();
    }
"""
FIRST_FRAME_CONNECTION = """    readonly property int plasmapaperPlaybackRevision: 5
    Connections {
        target: background
        function onSig_backendFirstFrame(backname) {
            background.plasmapaperFirstFrame = true;
            background.autoPause();
        }
    }
"""


def repair_first_frame(text):
    if 'readonly property int plasmapaperPlaybackRevision: 5' in text:
        return text
    text=text.replace(FIRST_FRAME_HANDLER, '')
    if any('readonly property int plasmapaperPlaybackRevision: '+str(v) in text for v in (2,3,4)):
        for version in (2,3,4):
            text=text.replace('plasmapaperPlaybackRevision: '+str(version), 'plasmapaperPlaybackRevision: 5')
    else:
        text=text.replace('    property bool plasmapaperFirstFrame: false',
                          FIRST_FRAME_CONNECTION + '    property bool plasmapaperFirstFrame: false', 1)
    text=text.replace('        visible: !background.plasmapaperFirstFrame\n',
                      '        visible: !background.plasmapaperFirstFrame && background.nowBackend !== "InfoShow"\n', 1)
    return text.replace('    Image {\n        anchors.fill: parent\n        source: wallpaper.configuration.PlasmaPaperPreview',
                        '    Image {\n        z: 1\n        anchors.fill: parent\n        source: wallpaper.configuration.PlasmaPaperPreview', 1)


PREVIEW = '''    Image {
        id: plasmapaperLoadingFrame
        z: 1
        anchors.fill: parent
        source: wallpaper.configuration.PlasmaPaperPreview
        fillMode: Image.Stretch
        opacity: 1
        visible: opacity > 0 && background.nowBackend !== "InfoShow"
        cache: false
        Component.onCompleted: if (background.plasmapaperFirstFrame) opacity = 0
        NumberAnimation {
            id: plasmapaperReveal
            target: plasmapaperLoadingFrame
            property: "opacity"
            from: 1; to: 0
            duration: background.reducedMotion ? 0 : 320
            easing.type: Easing.InOutCubic
        }
        Connections {
            target: background
            function onPlasmapaperFirstFrameChanged() {
                if (background.plasmapaperFirstFrame) plasmapaperReveal.restart();
                else {
                    plasmapaperReveal.stop();
                    plasmapaperLoadingFrame.opacity = 1;
                }
            }
        }
    }'''


def transition_preview(text):
    if 'id: plasmapaperLoadingFrame' in text:
        start=text.index('    Image {\n        id: plasmapaperLoadingFrame')
        depth=0
        for end in range(text.index('{',start),len(text)):
            if text[end]=='{':depth+=1
            elif text[end]=='}':
                depth-=1
                if depth==0:return text[:start]+PREVIEW+text[end+1:]
        raise RuntimeError('The loading frame block is incomplete.')
    return re.sub(r'    Image \{\n(?:        z: 1\n)?        anchors.fill: parent\n        source: wallpaper.configuration.PlasmaPaperPreview\n.*?\n    \}',
                  lambda match: PREVIEW,text,count=1,flags=re.S)


def isolate_scene_player(text):
    text=text.replace('if(type_changed || (path_changed && type !== "scene") || !backendLoader.item || is_infobackend || !source || web_wid_changed)',
                      'if(type_changed || path_changed || is_infobackend || !source || web_wid_changed)')
    return text.replace('        } else if(path_changed) {\n            background.plasmapaperFirstFrame = false;\n            backendLoader.item.source = path;\n        }\n        backendWorkshopId = wid;',
                        '        }\n        backendWorkshopId = wid;', 1)


LOADER='''        property int plasmapaperGeneration: 0
        property bool plasmapaperRetiring: false
        property var plasmapaperPending: null
        function load(url, properties) {
            plasmapaperGeneration++;
            plasmapaperPending = {url: url, properties: properties,
                                  source: background.wallpaperPath, generation: plasmapaperGeneration};
            background.plasmapaperFirstFrame = false;
            if (item) {
                const previous = item;
                item = null;
                plasmapaperRetiring = true;
                if (typeof previous.pause === "function") previous.pause();
                previous.visible = false;
                previous.Component.destruction.connect(function() {
                    Qt.callLater(function() {
                        backendLoader.plasmapaperRetiring = false;
                        backendLoader.plasmapaperMount();
                    });
                });
                previous.destroy();
            } else if (!plasmapaperRetiring) {
                Qt.callLater(function() { backendLoader.plasmapaperMount(); });
            }
        }
        function plasmapaperMount() {
            if (plasmapaperRetiring || !plasmapaperPending) return;
            const request = plasmapaperPending;
            plasmapaperPending = null;
            const component = Qt.createComponent(request.url);
            if (component.status !== Component.Ready) {
                loadInfoShow(component.errorString());
                return;
            }
            let created;
            try { created = component.createObject(backendLoader, request.properties); }
            catch (error) { loadInfoShow(String(error)); return; }
            if (!created) return;
            if (request.generation !== plasmapaperGeneration) { created.destroy(); return; }
            item = created;
            if (typeof created.source !== "undefined") created.source = request.source;
            _fadeOpacity = 1.0;
            loaded();
            background.autoPause();
        }
'''


def patch(root):
    root=Path(root);main=root/'contents/ui/main.qml';schema=root/'contents/config/main.xml'
    text=main.read_text()
    if 'property int plasmapaperGeneration:' in text:
        repaired=transition_preview(isolate_scene_player(repair_first_frame(text)))
        if repaired==text:return False
        main.write_text(repaired)
        return True
    start=text.index('        function load(url, properties) {')
    end=text.index('        function loadInfoShow(info)',start)
    if 'this.item.destroy(100)' not in text[start:end]:
        raise RuntimeError('Install the supported v1.5 playback release before updating playback.')
    text=text[:start]+LOADER+text[end:]
    anchor='        backendLoader.load(qmlsource, properties);\n        backendLoader.item.source = background.wallpaperPath;\n        sourceCallback();'
    if anchor not in text:raise RuntimeError('The playback loader is not compatible with this update.')
    text=text.replace(anchor,'        backendLoader.load(qmlsource, properties);')
    text=text.replace('if(type_changed || is_infobackend || !source || web_wid_changed)',
                      'if(type_changed || path_changed || is_infobackend || !source || web_wid_changed)')
    text=text.replace('        } else if(path_changed) {\n            backendLoader.item.source = path;\n        }','        }')
    text=text.replace('        lauchPauseTimer.start();','        background.autoPause();')
    text=text.replace('id: sourcePauseTimer\n        running: false\n        repeat: false\n        interval: 200',
                      'id: sourcePauseTimer\n        running: false\n        repeat: false\n        interval: 0')
    text=text.replace('    signal sig_backendFirstFrame(string backname)', '''    property bool plasmapaperFirstFrame: false
    Image {
        anchors.fill: parent
        source: wallpaper.configuration.PlasmaPaperPreview
        fillMode: Image.Stretch
        visible: !background.plasmapaperFirstFrame
        cache: true
    }
    signal sig_backendFirstFrame(string backname)''')
    text=transition_preview(isolate_scene_player(repair_first_frame(text)))
    config=schema.read_text()
    if 'name="PlasmaPaperPreview"' not in config:
        config=config.replace('  </group>','    <entry name="PlasmaPaperPreview" type="String"><default></default></entry>\n  </group>',1)
    main.write_text(text);schema.write_text(config)
    return True
