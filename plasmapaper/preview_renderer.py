import json
from pathlib import Path
import sys
import tempfile
import os


def qml_source(request):
    from PyQt6.QtCore import QUrl
    item=request['item'];spec=request['spec'];w,h=request['size']
    source=json.dumps(QUrl.fromLocalFile(item['file']).toString())
    props=spec['engine'].get('properties',{})
    if item['type']=='scene':
        assets=json.dumps(QUrl.fromLocalFile(str(Path(item['library'])/'steamapps/common/wallpaper_engine/assets')).toString())
        body='''SceneViewer {
            id: sceneFrame
            anchors.centerIn: parent
            property bool keepAspect: %s
            width: keepAspect && nativeAspectRatio > 0 ? Math.max(root.width,root.height*nativeAspectRatio) : root.width
            height: keepAspect && nativeAspectRatio > 0 ? width/nativeAspectRatio : root.height
            source: %s; assets: %s
            fps: 15; muted: true; speed: %s
            systemAudioCapture: false
            fillMode: SceneViewer.STRETCH
            userProperties: %s
            Component.onCompleted: play()
            onFirstFrame: root.ready()
            onSceneLoadFailed: root.failed()
        }''' % ('true' if spec['mode']!='stretch' else 'false',source,assets,json.dumps(spec['engine'].get('speed',1)),json.dumps(json.dumps(props)))
        from .native_playback import available
        imports='import PlasmaPaper.Scene 1.0' if available() else 'import com.github.captsilver.wallpaperEngineKde 1.2'
    else:
        values={key:{'value':props.get(key,value.get('value'))} for key,value in item['properties'].items() if isinstance(value,dict)}
        apply='if(window.wallpaperPropertyListener && window.wallpaperPropertyListener.applyUserProperties) window.wallpaperPropertyListener.applyUserProperties('+json.dumps(values)+');'
        shim='window.wallpaperRegisterAudioListener=function(){};window.wallpaperRegisterMediaPropertiesListener=function(){};window.wallpaperRegisterMediaPlaybackListener=function(){};'
        body='''WebEngineView {
            anchors.fill: parent
            url: %s
            audioMuted: true
            Component.onCompleted: {
                userScripts.insert([{name: "wallpaper-preview", injectionPoint: WebEngineScript.DocumentCreation,
                                     worldId: WebEngineScript.MainWorld, sourceCode: %s}]);
                settings.playbackRequiresUserGesture=false;
            }
            onLoadingChanged: function(request) {
                if(request.status === WebEngineView.LoadSucceededStatus) {
                    runJavaScript(%s); root.ready();
                } else if(request.status === WebEngineView.LoadFailedStatus) root.failed();
            }
        }''' % (source,json.dumps(shim),json.dumps(apply))
        imports='import QtWebEngine'
    return '''import QtQuick
%s
Rectangle {
 id: root
 width: %d; height: %d; color: %s
 property var frameItem: %s
 signal ready()
 signal failed()
 %s
}
''' % (imports,w,h,json.dumps(spec['color']),'sceneFrame' if item['type']=='scene' else 'root',body)


def main():
    request=json.loads(Path(sys.argv[1]).read_text())
    data=Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))
    module=data/'plasmapaper-playback/qml'
    os.environ['QML_IMPORT_PATH']=str(module)+os.pathsep+os.environ.get('QML_IMPORT_PATH','')
    from PyQt6.QtCore import QUrl,QTimer,Qt,QSize
    from PyQt6.QtGui import QGuiApplication
    from PyQt6.QtQuick import QQuickView
    app=QGuiApplication(['plasmapaper-preview'])
    view=QQuickView();view.setFlags(Qt.WindowType.Tool|Qt.WindowType.FramelessWindowHint|Qt.WindowType.BypassWindowManagerHint|Qt.WindowType.WindowDoesNotAcceptFocus)
    with tempfile.TemporaryDirectory(prefix='plasmapaper-render-') as directory:
        path=Path(directory)/'frame.qml';path.write_text(qml_source(request))
        view.setSource(QUrl.fromLocalFile(str(path)))
        if view.status()==QQuickView.Status.Error:return 1
        ready=False
        grab=None
        def capture():
            nonlocal grab
            item=view.rootObject().property('frameItem')
            scale=min(1280/item.width(),1280/item.height(),1)
            grab=item.grabToImage(QSize(max(1,round(item.width()*scale)),max(1,round(item.height()*scale))))
            if grab is None:
                app.exit(1);return
            def save():
                if grab.image().isNull() or not grab.saveToFile(request['output']):app.exit(1)
                else:app.quit()
            grab.ready.connect(save)
        def loaded():
            nonlocal ready
            if not ready:
                ready=True;QTimer.singleShot(800,capture)
        view.rootObject().ready.connect(loaded)
        view.rootObject().failed.connect(lambda:app.exit(1))
        view.setPosition(-10000,-10000);view.resize(*request['size']);view.show()
        QTimer.singleShot(18000,lambda:app.exit(1))
        result=app.exec()
        view.close()
        return result


if __name__=='__main__':raise SystemExit(main())
