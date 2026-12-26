# Digital Image Enhancement and Analysis System

A web application for improving and analyzing images. Upload a photo, apply an
image processing technique, compare the result with the original, and save it.
For use in class, it also shows how each technique works out single pixels, with
the real numbers of the image.

## Run the application

You need Python 3.11 or newer. Node.js is not needed, because the built interface
is included. A virtual environment is recommended, but optional.

```bash
git clone https://github.com/i-ahmad615/DIP_Project.git
cd DIP_Project
pip install -r backend/requirements.txt
python run.py
```

The browser opens at http://127.0.0.1:8000. If that port is in use, choose another
one with `python run.py --port 8080`.

## Setup

The application runs without any setup and then only asks for a name. To use
accounts and emails, set these environment variables before you start it:

| Variable | Purpose |
|---|---|
| `ADMIN_PASSWORD` | Turns on accounts. Log in as `admin` with this password. |
| `MAIL_ADDRESS` | Gmail address that sends the codes for registration and new passwords |
| `MAIL_APP_PASSWORD` | App password of that Gmail account |
| `SESSION_MINUTES` | Optional: minutes without use until logout (default 60) |

Never write these passwords into a file of the repository.

## Online version

The application is also online at https://image-enhancement-system-lgu.vercel.app.
Every push to the `main` branch updates it. A few things differ from running it on
your own computer:

- Files over 4 MB are uploaded as a smaller JPG copy. TIFF files over 4 MB must be
  converted first.
- The first image after a quiet time takes a moment longer, because the server sleeps
  when nobody uses it.
- The accounts and the activity log are kept in a private Vercel Blob store.
- Computing time is limited for each person.

## Project structure

```
run.py                starts the application
backend/
  app/
    main.py           web routes
    operations/       the image processing techniques, one file per group
    explain.py        works out single pixels step by step
    imaging.py        reads, describes, and writes images
    store.py          images held in memory
    accounts.py       login, users, and administrators
    static/           built interface (made by `npm run build` in frontend/)
  tests/              automated tests and a load test
  vercel.json         settings for the online version
frontend/
  src/                React interface
```

## Tests

```bash
pip install -r backend/requirements-dev.txt
cd backend
python -m pytest
```

The filters are compared with separate NumPy calculations written directly from the
formulas.
