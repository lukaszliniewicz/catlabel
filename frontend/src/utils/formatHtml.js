import { useStore } from '../store';

/** Indent HTML, unless it changed while the formatter was loading. */
export const formatHtml = async (html, read, write) => {
  const session = useStore.getState().documentSessionId;
  const fail = message => useStore.setState({ apiError: message });
  try {
    const { default: beautify } = await import('js-beautify');
    const state = useStore.getState();
    if (state.documentSessionId !== session || read(state) !== html) return fail('The design changed while it was being tidied up. Your latest edits were kept.');
    return write(beautify.html(html, { indent_size: 2 }));
  } catch (error) {
    return fail(error.message || 'The HTML could not be tidied up. Your content was kept.');
  }
};
