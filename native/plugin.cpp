#include <QQmlExtensionPlugin>
#include <QQmlEngine>
#include <qqml.h>
#include <QQuickItemGrabResult>
#include <QSaveFile>
#include <QtConcurrent/QtConcurrentRun>
#include "SceneBackend.hpp"
class FrameCache final : public QObject {
    Q_OBJECT
public:
    Q_INVOKABLE void save(QObject* object,const QUrl& target) {
        auto* result=qobject_cast<QQuickItemGrabResult*>(object);
        if(!result || !target.isLocalFile()) return;
        const QImage image=result->image();
        const QString path=target.toLocalFile();
        (void)QtConcurrent::run([image,path] {
            QSaveFile file(path);
            if(file.open(QIODevice::WriteOnly) && image.save(&file,"PNG")) file.commit();
        });
    }
};
class PlasmaPaperScenePlugin final : public QQmlExtensionPlugin {
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QQmlExtensionInterface_iid)
public:
    void registerTypes(const char* uri) override {
        qmlRegisterType<plasmapaperscenebackend::SceneObject>(uri,1,0,"SceneViewer");
        qmlRegisterSingletonType<FrameCache>(uri,1,0,"FrameCache",[](QQmlEngine*,QJSEngine*) -> QObject* { return new FrameCache; });
    }
};
#include "plugin.moc"
