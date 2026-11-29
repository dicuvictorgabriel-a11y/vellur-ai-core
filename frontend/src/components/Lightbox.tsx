import { useEffect } from "react";
import { Close } from "@carbon/icons-react";

export function Lightbox({ url, caption, onClose }: { url: string; caption?: string; onClose: () => void }) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="nova-lightbox" role="dialog" aria-modal="true" aria-label="Image preview" onClick={onClose}>
      <figure className="nova-lightbox-figure" onClick={(e) => e.stopPropagation()}>
        <img src={url} alt={caption || ""} />
        {caption ? <figcaption>{caption}</figcaption> : null}
      </figure>
      <button type="button" className="nova-lightbox-close" aria-label="Close image preview" onClick={onClose}>
        <Close size={20} />
      </button>
    </div>
  );
}
