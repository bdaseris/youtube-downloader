import type { ReactNode } from 'react';

type Option<T extends string> = { value: T; name: string };

export function Search({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <label className="field search">
      Pesquisar
      <input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder="Título, canal ou link" />
    </label>
  );
}

type PickProps<T extends string> = { label: string; value: T; options: Option<T>[]; onChange: (value: T) => void };

export function Pick<T extends string>({ label, value, options, onChange }: PickProps<T>) {
  return (
    <label className="field">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value as T)}>
        {options.map((o) => <option key={o.value} value={o.value}>{o.name}</option>)}
      </select>
    </label>
  );
}

export function Pager({ page, size, total, onPage }: { page: number; size: number; total: number; onPage: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / size));
  if (pages === 1 && page === 0) return null;
  return (
    <nav className="pager" aria-label="Páginas">
      <button disabled={page === 0} onClick={() => onPage(page - 1)}>Anterior</button>
      <span>Página {page + 1} de {pages}</span>
      <button disabled={page + 1 >= pages} onClick={() => onPage(page + 1)}>Próxima</button>
    </nav>
  );
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="empty">
      <h3>{title}</h3>
      <p>{children}</p>
    </div>
  );
}
