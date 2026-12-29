# API

The pages use this API, and scripts on your network can too. It has no version yet and may change between releases. The contract is [backend/openapi.json](../../../backend/openapi.json); this page is made from it.

- If a passphrase is set, sign in first with `POST /api/session`; the answer sets a cookie.
- Changes that a page of another web site asks for are refused.
- Long lists come in pages. Pass the `next_cursor` of an answer as `cursor` to get the next one.
- A round's model names and grades are left out until its scores are saved.
- The upload itself speaks the [tus protocol](https://tus.io/protocols/resumable-upload) on `/api/uploads/files`; the contract below lists only the delete of a file there.

<!-- generate: routes -->
