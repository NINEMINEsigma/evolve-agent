import { useCallback, useRef, useState, type CSSProperties, type ReactNode } from "react";
import MediaPlaybackControls from "./MediaPlaybackControls";
import labels from "./mediaPlaybackLabels.json";

interface MediaPlayerProps {
  kind: "audio" | "video";
  src?: string;
  poster?: string;
  style?: CSSProperties;
  children?: ReactNode;
  chatSkin?: boolean;
  autoPlay?: boolean;
  loop?: boolean;
  muted?: boolean;
  preload?: string;
  label?: string;
  className?: string;
  onPlayer?: (element: HTMLMediaElement | null) => void;
  onLoadedMetadata?: () => void;
  onError?: () => void;
}

export default function MediaPlayer({ kind, src, poster, style, children, chatSkin, autoPlay, loop, muted, preload,
  label, className, onPlayer, onLoadedMetadata, onError }: MediaPlayerProps) {
  const player = useRef<HTMLMediaElement | null>(null);
  const container = useRef<HTMLSpanElement | null>(null);
  const [failedSource, setFailedSource] = useState<string | null>(null);
  const failed = failedSource === (src ?? "");
  const attachPlayer = useCallback((element: HTMLMediaElement | null) => {
    if (element === null) player.current?.pause();
    player.current = element;
    onPlayer?.(element);
  }, [onPlayer]);
  const mediaProps = {
    src, autoPlay, loop, muted, preload: preload ?? "metadata", ref: attachPlayer,
    onLoadedMetadata: () => { setFailedSource(null); onLoadedMetadata?.(); },
    onError: () => { setFailedSource(src ?? ""); onError?.(); },
  };

  return (
    <span ref={container} className={`media-player-surface${className ? ` ${className}` : ""}`}
      data-media-kind={kind} data-chat-media-player={chatSkin ? kind : undefined}
      style={style} role="group" aria-label={label ?? labels[kind]}>
      {kind === "audio" ? <audio {...mediaProps}>{children}</audio>
        : <video {...mediaProps} playsInline poster={poster}>{children}</video>}
      <MediaPlaybackControls player={player} container={container} video={kind === "video"} failed={failed} />
      {failed && !onError && <span className="media-playback-error" role="alert">{labels.loadFailed}</span>}
    </span>
  );
}
