// The on-screen keyboard can pan and shrink only the visual viewport.
// Leave normal desktop sizing and pinch zoom to the browser.
export function watchDialogueViewport(root, host = window) {
  const viewport = host.visualViewport;
  if (!viewport) return () => {};
  const reset = () => {
    root.classList.remove('keyboard-open', 'keyboard-compact');
    root.style.removeProperty('--visible-top');
    root.style.removeProperty('--visible-height');
  };
  function sync() {
    const { height, offsetTop, scale } = viewport;
    if (!height || Math.abs(scale - 1) > 0.05 || host.innerHeight - height < 80) {
      reset();
      return;
    }
    root.style.setProperty('--visible-top', Math.max(0, Math.round(offsetTop)) + 'px');
    root.style.setProperty('--visible-height', Math.floor(height) + 'px');
    root.classList.add('keyboard-open');
    root.classList.toggle('keyboard-compact', height < 250);
  }
  viewport.addEventListener('resize', sync);
  viewport.addEventListener('scroll', sync);
  host.addEventListener('resize', sync);
  sync();
  return () => {
    viewport.removeEventListener('resize', sync);
    viewport.removeEventListener('scroll', sync);
    host.removeEventListener('resize', sync);
    reset();
  };
}
