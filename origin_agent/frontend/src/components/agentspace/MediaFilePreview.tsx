import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import type { AgentspaceMediaSourceLease, AgentspaceMediaType } from "../../types";
import { acquireAgentspaceMediaSource } from "../../services/agentspaceMediaApi";
import Lightbox from "../Lightbox";
import MediaPlayer from "../primitives/MediaPlayer";
import labels from "./mediaLabels.json";

export interface MediaFilePreviewProps {
  path: string;
  name: string;
  mediaType: AgentspaceMediaType;
  cacheKey: string;
  onRefresh(): void;
}

type PreviewState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | {
      status: "ready";
      identity: string;
      url: string;
      mimeType: string;
      size: number | null;
      isCurrent(): boolean;
      attachPlayer(element: HTMLMediaElement | null): void;
    };

export default function MediaFilePreview({ path, name, mediaType, cacheKey, onRefresh }: MediaFilePreviewProps) {
  const [source, setSource] = useState<PreviewState>({ status: "loading" });
  const [loaded, setLoaded] = useState(false);
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const identity = `${path}\0${cacheKey}\0${mediaType}`;

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    let lease: AgentspaceMediaSourceLease | null = null;
    let player: HTMLMediaElement | null = null;
    const stopPlayer = () => {
      const element = player;
      player = null;
      if (element) {
        element.pause();
        element.removeAttribute("src");
        element.load();
      }
    };
    const attachPlayer = (element: HTMLMediaElement | null) => {
      if (element === null) {
        stopPlayer();
      } else if (active) {
        player = element;
      }
    };
    setSource({ status: "loading" });
    setLoaded(false);
    setLightboxOpen(false);
    void acquireAgentspaceMediaSource(path, cacheKey, controller.signal).then((acquired) => {
      if (!active) {
        acquired.release();
        return;
      }
      lease = acquired;
      setSource({
        status: "ready", identity, url: acquired.url, mimeType: acquired.mimeType,
        size: acquired.size, isCurrent: () => active, attachPlayer,
      });
    }).catch((error: unknown) => {
      if (!active || controller.signal.aborted) return;
      setSource({ status: "error", message: error instanceof Error ? error.message : labels.sourceFailed });
    });
    return () => {
      active = false;
      controller.abort();
      stopPlayer();
      lease?.release();
    };
  }, [path, cacheKey, identity]);

  const currentSource = source.status === "ready" && source.identity === identity ? source : null;
  return (
    <section className="agentspace-media-preview" aria-label={`${name} ${labels.readOnly}`}>
      <div className="agentspace-media-heading">
        <strong>{name}</strong>
        <span>{labels.mediaTypes[mediaType]}</span>
        <span>{labels.readOnly}</span>
        {currentSource?.mimeType && <span>{currentSource.mimeType}</span>}
      </div>
      {source.status === "error" ? (
        <div className="agentspace-media-message" role="alert">
          <p>{source.message}</p>
          <button className="agentspace-editor-action" onClick={onRefresh} aria-label={labels.retry}>{labels.retry}</button>
        </div>
      ) : (
        <div className={`agentspace-media-content is-${mediaType}`}>
          {(!currentSource || !loaded) && <p className="agentspace-media-loading" role="status">{labels.loading}</p>}
          {currentSource && mediaType === "image" && (
            <>
              <img
                src={currentSource.url}
                alt={labels.imageAlt.replace("{name}", name)}
                onLoad={() => { if (currentSource.isCurrent()) setLoaded(true); }}
                onError={() => {
                  if (currentSource.isCurrent()) setSource({ status: "error", message: labels.loadFailed });
                }}
              />
              {loaded && <button className="agentspace-editor-action agentspace-media-enlarge"
                aria-label={labels.enlarge} onClick={() => setLightboxOpen(true)}>{labels.enlarge}</button>}
            </>
          )}
          {currentSource && mediaType !== "image" && (
            <MediaPlayer
              key={currentSource.identity}
              kind={mediaType} src={currentSource.url} className="agentspace-media-player"
              label={(mediaType === "audio" ? labels.audioLabel : labels.videoLabel).replace("{name}", name)}
              onPlayer={currentSource.attachPlayer}
              onLoadedMetadata={() => { if (currentSource.isCurrent()) setLoaded(true); }}
              onError={() => {
                if (currentSource.isCurrent()) setSource({ status: "error", message: labels.loadFailed });
              }}
            />
          )}
        </div>
      )}
      {currentSource && mediaType === "image" && lightboxOpen && createPortal(
        <Lightbox src={currentSource.url} onClose={() => setLightboxOpen(false)} />,
        document.body,
      )}
    </section>
  );
}
