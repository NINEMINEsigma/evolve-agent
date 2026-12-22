import { useEffect, useState } from "react";
import type { RefObject } from "react";
import labels from "./mediaPlaybackLabels.json";
import "../../styles/media-playback.css";

interface MediaPlaybackControlsProps {
  player: RefObject<HTMLMediaElement | null>;
  container: RefObject<HTMLElement | null>;
  video: boolean;
  failed: boolean;
}

const initialPlayback = { duration: 0, currentTime: 0, playing: false, muted: false, volume: 1 };

function readPlayback(element: HTMLMediaElement) {
  const duration = Number.isFinite(element.duration) && element.duration > 0 ? element.duration : 0;
  return {
    duration,
    currentTime: duration === 0 ? 0 : Math.min(duration, element.currentTime),
    playing: !element.paused && !element.ended,
    muted: element.muted,
    volume: element.volume,
  };
}

function formatTime(seconds: number): string {
  const total = Math.floor(seconds);
  const minutes = Math.floor(total / 60);
  return `${minutes}:${String(total % 60).padStart(2, "0")}`;
}

export default function MediaPlaybackControls({ player, container, video, failed }: MediaPlaybackControlsProps) {
  const [playback, setPlayback] = useState(initialPlayback);
  const [fullscreen, setFullscreen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    const element = player.current;
    if (!element) return;
    const synchronize = () => setPlayback(readPlayback(element));
    const clearError = () => setActionError(null);
    const events = ["loadedmetadata", "durationchange", "timeupdate", "seeking", "play", "pause", "ended", "volumechange", "emptied"];
    events.forEach((event) => element.addEventListener(event, synchronize));
    element.addEventListener("loadstart", clearError);
    synchronize();
    return () => {
      events.forEach((event) => element.removeEventListener(event, synchronize));
      element.removeEventListener("loadstart", clearError);
    };
  }, [player, video]);

  useEffect(() => {
    if (!video || !document.fullscreenEnabled) return;
    const synchronize = () => setFullscreen(document.fullscreenElement === container.current);
    document.addEventListener("fullscreenchange", synchronize);
    return () => document.removeEventListener("fullscreenchange", synchronize);
  }, [container, video]);

  const togglePlayback = async () => {
    const element = player.current;
    if (!element) return;
    setActionError(null);
    if (!element.paused && !element.ended) {
      element.pause();
      return;
    }
    try {
      await element.play();
    } catch (error) {
      if (player.current !== element || (error instanceof DOMException && error.name === "AbortError")) return;
      setActionError(labels.playbackFailed);
    }
  };

  const toggleFullscreen = async () => {
    const element = container.current;
    if (!element) return;
    setActionError(null);
    try {
      if (document.fullscreenElement === element) await document.exitFullscreen();
      else await element.requestFullscreen();
    } catch {
      if (container.current === element) setActionError(labels.fullscreenFailed);
    }
  };

  return <span className="media-playback-controls" data-player-part="panel" role="group" aria-label={labels.playbackControls}>
    <span className="media-playback-progress">
      <span data-player-part="current-time">{formatTime(playback.currentTime)}</span>
      <input className="media-playback-slider" data-player-part="timeline" type="range" min={0} max={playback.duration} step="any"
        aria-label={labels.seek} aria-valuetext={formatTime(playback.currentTime)} value={playback.currentTime}
        disabled={failed || playback.duration === 0} onChange={(event) => {
          const element = player.current;
          if (element) element.currentTime = event.currentTarget.valueAsNumber;
        }} />
      <span data-player-part="duration">{playback.duration > 0 ? formatTime(playback.duration) : "—"}</span>
    </span>
    <span className="media-playback-actions">
      <button className="media-playback-button" data-player-part="play" type="button" disabled={failed}
        onClick={() => void togglePlayback()}>{playback.playing ? labels.pause : labels.play}</button>
      <button className="media-playback-button" type="button" disabled={failed} aria-pressed={playback.muted}
        onClick={() => { if (player.current) player.current.muted = !player.current.muted; }}>{labels.mute}</button>
      <input className="media-playback-slider media-playback-volume" type="range" min={0} max={1} step={0.05}
        aria-label={labels.volume} value={playback.volume} disabled={failed} onChange={(event) => {
          const element = player.current;
          if (element) element.volume = event.currentTarget.valueAsNumber;
        }} />
      {video && document.fullscreenEnabled && <button className="media-playback-button" type="button" disabled={failed}
        onClick={() => void toggleFullscreen()}>{fullscreen ? labels.exitFullscreen : labels.fullscreen}</button>}
    </span>
    {actionError && !failed && <span className="media-playback-error" role="alert">{actionError}</span>}
  </span>;
}
