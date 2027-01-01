import { cleanup } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

/** jsdom has neither EventSource nor modal dialogs. */
export class FakeEventSource extends EventTarget {
  static last: FakeEventSource;
  onopen?: () => void;
  onerror?: () => void;
  constructor(public url: string) {
    super();
    FakeEventSource.last = this;
  }
  close() {}
}
vi.stubGlobal('EventSource', FakeEventSource);
HTMLDialogElement.prototype.showModal = function () { this.open = true; };
HTMLDialogElement.prototype.close = function () { this.open = false; };

afterEach(() => {
  cleanup();
  location.hash = '';
  localStorage.clear();
  FakeEventSource.last = undefined as unknown as FakeEventSource;
});
