# Digital Image Enhancement and Analysis System

A web application for improving and analyzing images. Upload a photo, apply an
image processing technique, compare the result with the original, and save it.

The image processing is written in Python with OpenCV and NumPy. The interface
is written in React.

## Run the application

You need Python 3.11 or newer. Node.js is not needed, because the built
interface is included.

1. Create a virtual environment (optional, but recommended):

   ```bash
   python -m venv .venv
   ```

2. Activate it. On Windows:

   ```bash
   .venv\Scripts\activate
   ```

   On macOS or Linux:

   ```bash
   source .venv/bin/activate
   ```

3. Install the requirements:

   ```bash
   pip install -r backend/requirements.txt
   ```

4. Start the application:

   ```bash
   python run.py
   ```

The browser opens at http://127.0.0.1:8000. If that port is in use, choose
another one with `python run.py --port 8080`.

## Online version

The application is also online at **https://image-enhancement-system-psi.vercel.app**.
Every push to the `main` branch updates it. Three things differ from running it on your
own computer:

- A request can carry at most 4.5 MB there, so files over 4 MB are uploaded as a
  smaller JPG copy. TIFF files over 4 MB must be converted first.
- The server sleeps when nobody uses the site, so the first image after a quiet time
  takes a moment longer. The start page does not wait for it.
- Several copies of the server can run at the same time, each with its own memory. When
  a copy does not know an image, the browser sends what is needed to make it again.

To put your own copy online, import the repository in Vercel and set the root
directory to `backend`. No other settings are needed. The server runs in Singapore;
to move it closer to your users, change `regions` in `backend/vercel.json`.

## How to use it

1. Upload an image or open a sample.
2. Choose a technique on the left and adjust its settings on the right.
3. Select **Apply**. The result appears next to the original, with a histogram of each.
4. To apply another technique on top of a result, select **Use as input**.
5. To compare techniques with each other, open **Compare** and pick up to four images.
6. Select **Save** to download the full-size image as PNG, JPG, BMP, or TIFF.

Zoom with the mouse wheel and drag to move. Double-click to fit the image again.

## Techniques

| Group | Technique | How it works |
|---|---|---|
| Convert | Grayscale | Weighted sum (0.299 R + 0.587 G + 0.114 B) or plain average |
| Convert | Binary | Global threshold |
| Channels | RGB channels | Red, green, and blue as separate images |
| Geometry | Mirror | Horizontal and vertical |
| Geometry | Resize | Nearest-neighbor, bilinear, and bicubic interpolation |
| Enhance | Contrast stretching | Linear stretch to 0–255, with optional clipping of extremes |
| Enhance | Histogram equalization | On brightness (Y of YCrCb) or on each channel |
| Smooth | Mean filter | Average of the neighborhood |
| Smooth | Gaussian filter | Weighted average with adjustable sigma |
| Sharpen | Laplacian filter | 4-neighbor or 8-neighbor kernel, subtracted from the image |
| Sharpen | High-pass filter | Image minus its local average, added back to the image |
| Edges | Sobel, Prewitt | X gradient, Y gradient, and combined magnitude |
| Edges | Canny | Gaussian smoothing and two thresholds |
| Threshold | Foreground separation | Otsu, manual, or adaptive, giving a mask, foreground, and background |
| Arithmetic | Addition, subtraction, multiplication | With a second image or a constant |
| Logical | AND, OR, NOT | On images converted to binary |

Good to know:

- When an operation uses two images of different sizes, the second is resized to
  match the first.
- Multiplying two images divides the product by 255, so the result stays in range.
- Photos on the screen are high-quality JPG previews, which load quickly. Zoom in until
  single pixels are visible to see the exact values. Techniques, histograms, and saved
  files always use the exact pixels.
- In the image information, *Contrast* is the standard deviation of the brightness.
- Images are limited to 40 MB and 50 megapixels. 16-bit images are converted to 8-bit,
  and transparent areas become white.
- The server keeps images in memory only. The browser keeps the uploaded files and the
  previews, so that the page can be reloaded. It deletes them when you remove the images,
  and clears leftovers older than a day the next time the page is opened.

## Project structure

```
run.py                      starts the application
backend/
  app/
    main.py                 web routes
    catalog.py              list of techniques and samples for the start page
    imaging.py              reading, describing, and writing images
    store.py                images held in memory
    operations/             one file per group of techniques
    samples/                sample images
    start/                  ready-made files for the start page
    static/                 built interface (generated)
  tests/                    tests for the techniques and the routes
  vercel.json               settings for the online version
frontend/
  src/
    App.tsx                 page layout
    store.ts                application state
    api/                    calls to the Python server
    components/             viewer, settings, histogram, history, and compare
```

Each technique is described once, in `backend/app/operations`. The interface
builds its settings panel from that description, so a new technique needs no
changes in the frontend. The interface reads the descriptions from
`backend/app/start/catalog.json`. `python run.py` writes that file again after a change,
so start the application once before you commit a new technique.

## Tests

```bash
pip install -r backend/requirements-dev.txt
```

```bash
cd backend && python -m pytest
```

The filters are compared with separate NumPy calculations written directly from
the formulas (`backend/tests/reference.py`).

## Changing the interface

This needs Node.js 22 or newer. Run the Python server in one terminal:

```bash
python run.py --no-browser
```

In a second terminal, start the development server, which reloads on every change:

```bash
cd frontend && npm install && npm run dev
```

When you are done, build the interface into `backend/app/static`:

```bash
cd frontend && npm run build
```

## Sample images

The samples come from the scikit-image data collection.

| Image | Source | License |
|---|---|---|
| Coffee cup | Rachel Michetti, Pikolo Espresso Bar | CC0 |
| Cat (contrast lowered for this project) | Stefan van der Walt | CC0 |
| Horse (converted to black and white) | Andreas Preuss | CC0 |
| Coins | Brooklyn Museum | No known copyright restrictions |
