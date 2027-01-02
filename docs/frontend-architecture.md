# Frontend architecture

The React application lives in `frontend/src`. Zustand owns editor state and actions, while Konva renders interactive canvas items. HTML page content is rendered as a separate sanitized layer and composited with Konva for preview, clean AI captures, local batch rendering, and headless API rendering.

## Document model

A project canvas has one physical width and height and one or more pages:

- `items` contains visual elements. Every element belongs to `pageIndex` (legacy elements without it are page 0).
- `pageLayouts` contains `{ pageIndex, htmlContent, activeTemplate }` for pages with HTML or a managed template.
- `currentPage` is editor UI state; it does not create inherited content.
- The canonical page list is the sorted union of item pages, layout pages, and the current page. A page reads only its exact items and exact layout.

Project hydration is atomic. It validates collection shapes, migrates legacy single-page HTML/templates, clamps batch/copy limits, rebuilds managed template markup at the loaded dimensions, clears selection, and can reset undo history when opening another project.

Change the design only through store actions, because undo does not record
`useStore.setState`; a lint rule checks this. An undo step also remembers the page
in view and the pages ticked for printing, and returns to them when it changes the
pages. Copy elements with `cloneItem`, which gives a group's contents new IDs too.

Elements are measured, resized, scaled and centred only in `domain/geometry.ts`. A
design may give sizes in percent of the label. They become printer dots when it is
opened, so the editor calculates with numbers alone.
`components/AddPanel.jsx` adds elements with `insertItem`, which makes them fit the label
and puts them in the free spot nearest to the middle.

`components/LeftRail.jsx` shows one panel at a time beside the canvas: Add, Templates,
Data, Projects or Assistant. Imports belong to the rail, so they go on when the panel
changes. `components/Inspector.jsx` on the other side shows the settings of the selection,
or of the label if nothing is selected.

`layout` in `state/slices/ui.js` names three widths of window. In a `wide` one (from
1280 px) both panels stand beside the canvas. In a `medium` one (from 900 px) the left
panel lies over the canvas and closes once it has done its work. In a `small` one the rail
is at the bottom, and one panel at a time takes the lower half, so the label stays in view.

`domain/variables.js` fills in `{{ }}` tags, and only when a label is drawn, so dates are
those of the day. Use `applyVarsToHtml` for HTML. `domain/fonts.js` names fonts for CSS
and Konva.

Text with `fit_to_width` is measured in `rendering/textFit.js`. In the editor
`state/autoFit.js` does this inside every store update that changes elements, rows,
settings or fonts, so actions need not think of it. Previews, captures and prints go
through `usePreparedDocument`, which loads the fonts, then measures, and only then lets
`HeadlessPage` draw. Canvas elements are exported directly; only HTML has to be turned
into a picture first. Every label is drawn once, and the server makes the copies.

`rendering/codes.js` draws barcodes and QR codes in whole dots at the size of their box,
and `codeProblem` says when the bars become too thin. Shades turn into black and white on
the server, in `rendering/renderer.py`, which also draws the preview of it.

`domain/zoom.ts` works out the zoom. It follows the window (`zoomScale` is null) until
somebody chooses one, and again when another design is opened.

`DocumentRecovery` keeps unsaved work in browser storage, under a key of its own for
each visit, so tabs never overwrite each other. Work that an earlier visit or another
tab left stays under its key until it is recovered or discarded.
Saving checks the structure of a design; the render budget applies only to previews
and printing.

The checked-in TypeScript document contract is generated from the backend schema.
`OutsideChangeNotice` says when somebody else has saved the open design, without replacing
a dirty canvas or resetting its undo history. Managed images load through the authenticated API
client and release temporary blob URLs after decoding.

`TopBar` holds what should never need looking for: the design and its state, undo, zoom,
the printer and Print. `PrintPanel` holds everything that decides what comes out of the
printer. What Print sends, and why it cannot, is worked out in `domain/printRequest.js`;
the store keeps the last result (`lastPrintReceipt`) and the last failure (`printProblem`).
Appearance and dithering belong to the browser and are kept by `utils/preferences.js`.

## Safety boundaries

- API calls use the shared client in `utils/apiClient.ts`, which checks HTTP status, applies request timeouts, preserves structured backend errors, and can validate decoded payloads.
- User/project HTML is sanitized immediately before every DOM insertion. The application CSP provides a second browser-enforced boundary.
- Batch records, matrix/sequence generation, print copies, total jobs, and total decoded render pixels have explicit limits.
- Local and headless rendering propagate failures and use timeouts; print preparation always leaves its busy state on success or failure.
- Printer and default-DPI changes preserve physical millimetre dimensions by scaling canvas geometry and elements together.

## Performance and UI

Store consumers use selectors instead of subscribing to the complete store. Canvas snap guides remain local to the editor and canvas nodes are memoized. The AI assistant, icon catalog, formatters, infrequent modals, and barcode/QR engines load on demand.

The assistant has one request at a time, in `useAiRequestOwner.js`. It lives outside the panel, so closing the panel or selecting an element does not end it. An edit, another project or a new chat does: the reply is dropped and the server stops asking the model. The server ends a turn after five minutes. After that, or after an error, the editor still applies what was done.

Dialogs trap focus, restore prior focus, support Escape where dismissal is valid, and expose dialog semantics. Project-tree rows and action menus are keyboard operable.

## Quality checks

Run these commands from `frontend/`:

```sh
npm run lint
npm test
npm run build
```

`npm run check` runs these checks plus TypeScript validation. Tests cover document/page isolation, history reset, AI setter contracts, hydration validation, batch/CSV limits, API errors and timeouts, and HTML sanitization.

The editor registers browser site tools when `document.modelContext` is available, falling back to older `navigator.modelContext` implementations.
Schemas come from the backend MCP registry, and calls return its original content
and structured results. Page teardown removes only registrations owned by this
editor. Successful design changes refresh project summaries; saved revisions
still require an explicit reload before replacing the current canvas. The
connection drawer is loaded on demand.
