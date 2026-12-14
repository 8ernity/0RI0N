"use client";
import React, { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, ImageOff, X } from "lucide-react";
import { api } from "../../lib/api-client";
import type { MessageAttachment } from "../../types/contracts";
import { ErrorBoundary } from "../common/ErrorBoundary";

interface MessageImagesProps {
  sessionId: string;
  attachments: MessageAttachment[];
}

/** Address of the picture: the local preview while sending, otherwise the file fetched with the user's login. */
function useAttachmentUrl(sessionId: string, attachment: MessageAttachment): string | null {
  const [fetched, setFetched] = useState<{ id: string; url: string } | null>(null);
  const { id, preview_url: previewUrl } = attachment;
  useEffect(() => {
    if (previewUrl) return;
    let cancelled = false;
    let objectUrl: string | null = null;
    api
      .getAttachmentBlob(sessionId, id)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setFetched({ id, url: objectUrl });
      })
      .catch(() => {
        if (!cancelled) setFetched({ id, url: "" });
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [sessionId, id, previewUrl]);
  if (previewUrl) return previewUrl;
  return fetched?.id === id ? fetched.url : null;
}

function Thumb({
  sessionId,
  attachment,
  single,
  onOpen,
}: {
  sessionId: string;
  attachment: MessageAttachment;
  single: boolean;
  onOpen: () => void;
}) {
  const url = useAttachmentUrl(sessionId, attachment);
  const size = single ? 240 : 112;
  if (url === "") {
    return (
      <div
        className="flex items-center justify-center gap-1.5 rounded-xl border px-3 text-[11.5px]"
        style={{ height: 64, borderColor: "var(--orion-border)", color: "var(--orion-text-secondary)" }}
        title={attachment.name}
      >
        <ImageOff className="h-3.5 w-3.5" />
        Image unavailable
      </div>
    );
  }
  return (
    <button
      type="button"
      onClick={onOpen}
      disabled={!url}
      aria-label={`Open ${attachment.name}`}
      title={attachment.name}
      className="overflow-hidden rounded-xl border cursor-zoom-in"
      style={{
        borderColor: "var(--orion-border)",
        backgroundColor: "var(--orion-surface)",
        width: single ? undefined : size,
        height: single ? undefined : size,
        minWidth: 48,
        minHeight: 48,
      }}
    >
      {url ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={url}
          alt={attachment.name}
          className={single ? "block max-h-[260px] max-w-full object-contain" : "h-full w-full object-cover"}
        />
      ) : (
        <span className="block animate-pulse" style={{ width: size, height: size }} />
      )}
    </button>
  );
}

function Lightbox({
  sessionId,
  attachments,
  index,
  onChange,
  onClose,
}: {
  sessionId: string;
  attachments: MessageAttachment[];
  index: number;
  onChange: (next: number) => void;
  onClose: () => void;
}) {
  const attachment = attachments[index];
  const url = useAttachmentUrl(sessionId, attachment);
  const count = attachments.length;
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
      if (event.key === "ArrowLeft" && count > 1) onChange((index - 1 + count) % count);
      if (event.key === "ArrowRight" && count > 1) onChange((index + 1) % count);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [count, index, onChange, onClose]);
  const control =
    "absolute flex h-10 w-10 items-center justify-center rounded-full bg-black/60 text-white cursor-pointer hover:bg-black/80";
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={attachment.name}
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/85 p-6"
      onClick={onClose}
    >
      {url ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={url}
          alt={attachment.name}
          className="max-h-full max-w-full rounded-lg object-contain"
          onClick={(event) => event.stopPropagation()}
        />
      ) : (
        <span className="text-[13px] text-white/80">Loading…</span>
      )}
      <button type="button" onClick={onClose} aria-label="Close picture" className={`${control} right-5 top-5`}>
        <X className="h-5 w-5" />
      </button>
      {count > 1 && (
        <>
          <button
            type="button"
            onClick={(event) => {
              event.stopPropagation();
              onChange((index - 1 + count) % count);
            }}
            aria-label="Previous picture"
            className={`${control} left-5 top-1/2 -translate-y-1/2`}
          >
            <ChevronLeft className="h-5 w-5" />
          </button>
          <button
            type="button"
            onClick={(event) => {
              event.stopPropagation();
              onChange((index + 1) % count);
            }}
            aria-label="Next picture"
            className={`${control} right-5 top-1/2 -translate-y-1/2`}
          >
            <ChevronRight className="h-5 w-5" />
          </button>
        </>
      )}
    </div>
  );
}

function MessageImagesInner({ sessionId, attachments }: MessageImagesProps) {
  const [openIndex, setOpenIndex] = useState<number | null>(null);
  if (attachments.length === 0) return null;
  return (
    <>
      <div className="flex flex-wrap justify-end gap-2" aria-label="Attached pictures">
        {attachments.map((attachment, index) => (
          <Thumb
            key={attachment.id}
            sessionId={sessionId}
            attachment={attachment}
            single={attachments.length === 1}
            onOpen={() => setOpenIndex(index)}
          />
        ))}
      </div>
      {openIndex !== null && attachments[openIndex] && (
        <Lightbox
          sessionId={sessionId}
          attachments={attachments}
          index={openIndex}
          onChange={setOpenIndex}
          onClose={() => setOpenIndex(null)}
        />
      )}
    </>
  );
}

export function MessageImages(props: MessageImagesProps) {
  return (
    <ErrorBoundary fallback={null}>
      <MessageImagesInner {...props} />
    </ErrorBoundary>
  );
}
