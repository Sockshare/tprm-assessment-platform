import { useEffect, useRef, useState } from 'react';
import { BookOpen, Building2, Search, type LucideIcon } from 'lucide-react';
import type { StandardSummary, Vendor } from './types';

export interface PaletteNavItem<K extends string> {
  key: K;
  label: string;
  group: string;
  icon: LucideIcon;
}

interface Props<K extends string> {
  navItems: PaletteNavItem<K>[];
  vendors: Vendor[];
  standards: StandardSummary[];
  activeVendorId: number | null;
  onNavigate: (key: K) => void;
  onSelectVendor: (id: number) => void;
  onSelectStandard: (id: string) => void;
  onClose: () => void;
}

interface Entry {
  id: string;
  section: string;
  label: string;
  hint: string;
  keywords: string;
  icon: LucideIcon;
  run: () => void;
}

/** Mount to open, unmount to close. The native modal dialog supplies the focus trap and focus restore. */
export default function CommandPalette<K extends string>({
  navItems, vendors, standards, activeVendorId, onNavigate, onSelectVendor, onSelectStandard, onClose,
}: Props<K>) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState('');
  const [cursor, setCursor] = useState(0);

  useEffect(() => {
    const dialog = dialogRef.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  const entries: Entry[] = [
    ...navItems.map((n) => ({
      id: `nav-${n.key}`, section: 'Navigation', label: n.label, hint: n.group, keywords: '', icon: n.icon,
      run: () => onNavigate(n.key),
    })),
    ...vendors.map((v) => ({
      id: `vendor-${v.id}`, section: 'Vendors', label: v.name,
      hint: v.id === activeVendorId ? 'Active vendor' : v.inherent_risk_tier,
      keywords: `${v.industry} ${v.delivery_model} ${v.business_owner} ${v.inherent_risk_tier}`, icon: Building2,
      run: () => onSelectVendor(v.id),
    })),
    ...standards.map((s) => ({
      id: `standard-${s.standard_id}`, section: 'Standards', label: s.name, hint: `${s.control_count} controls`,
      keywords: `${s.standard_id} ${s.standard_id.replace(/_/g, ' ')} ${s.category} ${s.version}`, icon: BookOpen,
      run: () => onSelectStandard(s.standard_id),
    })),
  ];

  const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
  const matches = entries.filter((e) => {
    const haystack = `${e.label} ${e.hint} ${e.keywords}`.toLowerCase();
    return terms.every((t) => haystack.includes(t));
  });
  const active = Math.min(cursor, matches.length - 1);

  const choose = (entry?: Entry) => {
    if (!entry) return;
    entry.run();
    onClose();
  };

  const moveTo = (index: number) => {
    const next = (index + matches.length) % matches.length;
    setCursor(next);
    document.getElementById(`palette-${matches[next].id}`)?.scrollIntoView({ block: 'nearest' });
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.nativeEvent.isComposing || matches.length === 0) return;
    if (e.key === 'ArrowDown') { e.preventDefault(); moveTo(active + 1); }
    if (e.key === 'ArrowUp') { e.preventDefault(); moveTo(active - 1); }
    if (e.key === 'Enter') { e.preventDefault(); choose(matches[active]); }
  };

  return (
    <dialog
      ref={dialogRef}
      className="palette"
      aria-label="Global search"
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div className="palette-body">
        <div className="palette-search">
          <Search size={17} aria-hidden />
          <input
            autoFocus
            role="combobox"
            aria-label="Search pages, vendors and standards"
            aria-expanded
            aria-controls="palette-results"
            aria-activedescendant={matches[active] ? `palette-${matches[active].id}` : undefined}
            placeholder="Search pages, vendors, standards..."
            value={query}
            onChange={(e) => { setQuery(e.target.value); setCursor(0); }}
            onKeyDown={handleKeyDown}
          />
          <kbd>Esc</kbd>
        </div>
        <div className="palette-results" id="palette-results" role="listbox" aria-label="Results">
          {matches.map((entry, i) => {
            const Icon = entry.icon;
            return (
              <div key={entry.id} role="presentation">
                {entry.section !== matches[i - 1]?.section && <div className="palette-section">{entry.section}</div>}
                <div
                  id={`palette-${entry.id}`}
                  role="option"
                  aria-selected={i === active}
                  className={`palette-item ${i === active ? 'active' : ''}`}
                  onMouseMove={() => { if (i !== active) setCursor(i); }}
                  onClick={() => choose(entry)}
                >
                  <Icon size={16} aria-hidden />
                  <span className="palette-label">{entry.label}</span>
                  <span className="palette-hint">{entry.hint}</span>
                </div>
              </div>
            );
          })}
          {matches.length === 0 && <div className="palette-empty">No results for “{query}”.</div>}
        </div>
        <div className="palette-footer"><span><kbd>↑</kbd> <kbd>↓</kbd> to move</span><span><kbd>Enter</kbd> to select</span></div>
      </div>
    </dialog>
  );
}
