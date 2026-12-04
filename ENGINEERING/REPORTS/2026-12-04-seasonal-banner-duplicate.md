# Duplicate a seasonal banner as a draft

An administrator can duplicate a saved banner from its editor. The new record keeps the image reference, content, display settings, order and button destination. It starts hidden and has no schedule. The previous banner retains its current settings and published state. The duplication uses the existing six-banner limit and checks the current document revision before saving.

## Verification

- 189 JavaScript tests and repository hygiene passed.
- The banner API tests cover copied fields, authorization, revision conflicts, the six-banner limit and unchanged public visibility.
- The Chromium banner journey verifies the draft title, image reuse and hidden state in the admin.
