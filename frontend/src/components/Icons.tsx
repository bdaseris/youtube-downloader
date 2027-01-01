import type { ReactNode } from 'react';

const icon = (shape: ReactNode) => () => (
  <svg
    className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"
  >
    {shape}
  </svg>
);

export const GridIcon = icon(<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z" />);
export const ListIcon = icon(<path d="M4 5h3v3H4zM4 16h3v3H4zM11 6.5h9M11 17.5h9" />);
export const DownloadIcon = icon(<path d="M12 4v11M7 10.5l5 5 5-5M4 20h16" />);
export const TrashIcon = icon(<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5" />);
export const CloseIcon = icon(<path d="M6 6l12 12M18 6L6 18" />);
export const PlayIcon = icon(<path d="M8 5l11 7-11 7z" />);
