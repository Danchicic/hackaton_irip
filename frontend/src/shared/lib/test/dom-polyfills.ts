/**
 * API браузера, которых нет в jsdom, но которые нужны Radix (меню, переключатели,
 * панели): ResizeObserver, pointer capture, scrollIntoView.
 * Вызывайте в `beforeAll` теста компонента с такими примитивами.
 */
export function installDomPolyfills() {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.scrollIntoView ??= () => {};
}
