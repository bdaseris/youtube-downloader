import { useState, type ReactNode } from 'react';

type Props = {
  src?: string;
  /** 0–100 while downloading: the picture is revealed up to this point. */
  progress?: number;
  label?: string;
  children?: ReactNode;
};

/** Video frame. During a download it develops from left to right with the real progress. */
export default function Frame({ src, progress, label, children }: Props) {
  const [failed, setFailed] = useState<string>();
  const image = src && src !== failed ? src : undefined;
  const developing = progress !== undefined;
  return (
    <div className={developing ? 'frame developing' : 'frame'} style={{ '--p': `${progress ?? 100}%` } as React.CSSProperties}>
      {image && <img src={image} alt="" loading="lazy" onError={() => setFailed(image)} />}
      {developing && (
        <>
          {image && <img className="latent" src={image} alt="" />}
          <div className="raster" />
          <div
            className="edge"
            role="progressbar"
            aria-label={label}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(progress)}
          />
        </>
      )}
      {children}
    </div>
  );
}
