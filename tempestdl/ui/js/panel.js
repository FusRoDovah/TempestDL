// Panels that cover the whole window. The page behind cannot be used meanwhile.

const behind = [document.querySelector('header'), document.querySelector('main')];

function show(panel, visible) {
  panel.hidden = !visible;
  behind.forEach((el) => { el.inert = visible; });
  document.documentElement.style.overflow = visible ? 'hidden' : '';
}

export const openPanel = (panel) => show(panel, true);
export const closePanel = (panel) => show(panel, false);
