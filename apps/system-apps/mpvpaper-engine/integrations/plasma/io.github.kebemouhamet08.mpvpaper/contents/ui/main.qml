import QtQuick
import QtMultimedia
import org.kde.plasma.plasmoid

WallpaperItem {
    id: root

    readonly property string mediaPath: root.configuration.VideoPath || ""
    readonly property bool isImage: Boolean(root.configuration.IsImage)
    readonly property string fallbackPath: root.configuration.FallbackImage || ""
    readonly property bool isPaused: Boolean(root.configuration.Paused)
    readonly property bool isMuted: root.configuration.Muted === undefined ? true : Boolean(root.configuration.Muted)
    readonly property int volumePercent: root.configuration.Volume === undefined ? 0 : Math.max(0, Math.min(100, Number(root.configuration.Volume)))
    readonly property real rateValue: root.configuration.PlaybackRate > 0 ? Number(root.configuration.PlaybackRate) : 1.0
    readonly property bool loopEnabled: root.configuration.Loops === undefined ? true : Boolean(root.configuration.Loops)
    readonly property string fitMode: root.configuration.FillMode || "cover"

    function mediaUrl(path) {
        if (!path)
            return "";
        if (path.indexOf("://") !== -1)
            return path;
        return "file://" + path;
    }

    function videoFillMode() {
        if (fitMode === "contain")
            return VideoOutput.PreserveAspectFit;
        if (fitMode === "stretch")
            return VideoOutput.Stretch;
        return VideoOutput.PreserveAspectCrop;
    }

    function imageFillMode() {
        if (fitMode === "contain")
            return Image.PreserveAspectFit;
        if (fitMode === "stretch")
            return Image.Stretch;
        return Image.PreserveAspectCrop;
    }

    function syncPlayback() {
        if (isImage || !mediaPath) {
            player.stop();
            return;
        }
        if (isPaused)
            player.pause();
        else
            player.play();
    }

    Rectangle {
        anchors.fill: parent
        color: "#000000"
    }

    AudioOutput {
        id: audioOutput
        muted: root.isMuted
        volume: root.volumePercent / 100.0
    }

    MediaPlayer {
        id: player
        source: (!root.isImage && root.mediaPath) ? root.mediaUrl(root.mediaPath) : ""
        audioOutput: audioOutput
        videoOutput: videoOutput
        playbackRate: root.rateValue
        loops: root.loopEnabled ? MediaPlayer.Infinite : 1
        onSourceChanged: root.syncPlayback()
    }

    VideoOutput {
        id: videoOutput
        anchors.fill: parent
        fillMode: root.videoFillMode()
        visible: !root.isImage && root.mediaPath !== "" && player.error === MediaPlayer.NoError
    }

    Image {
        id: stillImage
        anchors.fill: parent
        asynchronous: true
        smooth: true
        autoTransform: true
        fillMode: root.imageFillMode()
        source: root.isImage
            ? root.mediaUrl(root.mediaPath)
            : (player.error !== MediaPlayer.NoError ? root.mediaUrl(root.fallbackPath) : "")
        visible: root.isImage || (player.error !== MediaPlayer.NoError && root.fallbackPath !== "")
    }

    onIsImageChanged: syncPlayback()
    onMediaPathChanged: syncPlayback()
    onIsPausedChanged: syncPlayback()
    Component.onCompleted: syncPlayback()
}
