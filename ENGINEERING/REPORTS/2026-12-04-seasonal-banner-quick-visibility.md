# Quick hide and re-enable for seasonal banners

The editor shows a quick action for saved banners with an image. The action changes only the enabled flag. It preserves the image, title, schedule and shopping destination. Re-enabled banners follow their saved schedule, and the editor displays the resulting visibility state. The action asks the administrator to save any pending edits first.

The authenticated endpoint validates the banner revision, requires a usable image before enabling, and records changes in the admin audit log. The API and Chromium tests cover hiding and re-enabling, preserved settings, stale revisions, and the unsaved edits guard.
