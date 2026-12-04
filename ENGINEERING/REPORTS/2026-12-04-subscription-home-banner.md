# Homepage subscription banner

The subscription editor has an independent homepage banner switch. Existing offers keep the banner off until the owner enables it. The link appears under the hero only if at least one plan is visible in an enabled delivery city. Its label reflects the periods actually offered. It links to the subscription heading, which can receive keyboard focus.

## Validation

The subscription lifecycle checks defaults and strict input. JavaScript tests cover weekly, monthly, combined, restricted, and hidden states. The Chromium storefront scenario enables the banner through the editor, follows the link across viewport sizes, and verifies that disabling it leaves the subscription cards visible.
