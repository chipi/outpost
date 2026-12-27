// The training pages' palette verbs (UXS-003 rule 2, on libs/web/palette): go to a training or a section, pick a chart, move a round, the theme. Loaded by the first Ctrl/Cmd+K
// or press of Commands. Nothing here starts or changes a training: the Observatory only reads.
import { createRegistry } from '../../lib/palette/registry.js';
import { createPalette } from '../../lib/palette/palette.js';

// specs(): the verbs as they are now, [{id, title, section, keywords, run}]; onError(message)
export function mount(specs, onError) {
  const registry = {
    list(ctx) {
      const r = createRegistry();
      for (const s of specs()) r.register({ keywords: [], danger: 'none', ...s, run: async () => { try { await s.run(); } catch (e) { onError(e?.message || String(e)); } } });
      return r.list(ctx);
    },
    onChange: () => () => {},
  };
  return createPalette({ registry });
}
