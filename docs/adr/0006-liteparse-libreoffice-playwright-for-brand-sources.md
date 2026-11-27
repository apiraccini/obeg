# LiteParse with LibreOffice for documents, Playwright for websites

Every Brand source is read into text plus screenshots. Documents (PDF, DOCX, PPTX) go through LiteParse with OCR off, with LibreOffice in the image so Office files render too; uploaded images go to the model as they are, since LiteParse would resize them by their DPI metadata. Websites and HTML emails are fetched and parsed by our own code and browsed and screenshotted with Playwright's Chromium headless shell, one shared browser started with the app and a fresh context per use. The Learning agent, the website reader and the Studio `view_email` check all use it. (Amended 2026-11-27: it was the Chrome for Testing headless shell called from the command line; the Learning agent needs scrolling, element screenshots and overlay dismissal, which the CLI cannot do.) OCR is off because the vision model already reads the page screenshots. One general document reader that keeps the visual look (colours, logos, slide masters) mattered more than image size; the image grows by roughly 1.1 GB; Playwright's browser adds its own size, measured in the PLAN and noted below once built.

## Considered Options

All were measured on `python:3.14-slim` in November 2026.

- **Chrome for Testing CLI** (the original choice): no browsing, one process per screenshot; dropped when the Learning agent became an agent.
- **Kreuzberg** (+97 MB, ~100 formats): fastest, but scrambled reading order on layout-heavy brand PDFs and no slide images.
- **MarkItDown** (+203 MB): text only, broken tables on PDFs.
- **Docling, unstructured**: about 6 GB with torch; unstructured did not support Python 3.14 yet.
- **mammoth + python-pptx** (~35 MB): text only; brand images on slide masters are missed and nothing is rendered.

## Consequences

- The Docker image measures 2.54 GB (LibreOffice, Playwright's Chromium headless shell with its system libraries).
- HTML is not a LiteParse format, so the website reader is ours.
- Page screenshots are viewport-sized (1280×2000), not full-page, and may include cookie banners.
- Sites behind bot protection (Nespresso, Gucci) refuse the headless browser; the website is then read from its raw HTML, without a screenshot, and the user is warned.
