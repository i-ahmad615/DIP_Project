# Digital Image Enhancement and Analysis System

A web application for improving and analyzing images. Upload a photo, apply an
image processing technique, compare the result with the original, and save it.
For use in class, it also shows how each technique works out single pixels, with
the real numbers of the image.

This is a term project for the course Digital Image Processing at Lahore Garrison
University, Department of Computer Sciences (BSCS, 7th semester, Section C).

| Group member | Roll number |
|---|---|
| Ahmad Sharjeel | Fa-23/BSCS/085 |
| Nauman Sajjad | Fa-23/BSCS/086 |
| Wardah Fatima | Fa-23/BSCS/100 |
| Areej Zahra | Fa-23/BSCS/110 |
| Mahwish Abid | Fa-23/BSCS/114 |

Instructors: Mr. Rizwan Rasheed (Lab) and Aisha Riaz (Theory)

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

## Sign-in

On your own computer, the first page only asks for a name. To use accounts, choose a
password for the first administrator before you start the application. On Windows:

```bash
set ADMIN_PASSWORD=choose-a-password
```

On macOS or Linux:

```bash
export ADMIN_PASSWORD=choose-a-password
```

Then log in with the word `admin` and that password. The variable is only needed the first
time.

- Everybody else logs in with their email address and their password. Addresses of all
  providers are fine. There is one account for each address. The name is only shown, so
  several people can have the same one.
- Only the first administrator starts without an address and logs in with the word `admin`.
  **Add email** on the page **Users** gives that account an address, which then replaces the
  word.
- The profile icon at the right end of the header opens a menu with **My profile**. There
  people change their name or password, or delete their account. A new password and the
  deletion need the current password. The only administrator cannot be deleted.
- Wherever a password is chosen, it has to be typed twice, and both have to match.
- Administrators see the page **Users**. There they add people with a name, an email
  address, and a password, choose who else is an administrator, set new passwords, and
  delete accounts. A small window asks before somebody becomes an administrator. The list
  has pages, and a search by name or email address. The button next to **Role** puts the
  administrators, the users with an LGU email address, or the other users first.
- Administrators also see the page **Activity**: who logged in or out, wrong passwords,
  sign-ups, changes to accounts, and which techniques were applied to images, with the time,
  the network address, and the browser. Names of files and typed passwords are not written
  down. Entries are kept for up to 90 days. **Clear log** deletes all of them at once. A new
  entry then says who did that.
- The filter **Problems** on that page shows what the server could not finish: emails that
  were not sent, with the person and the reason, and work in the background that failed. An
  email is tried up to three times before that. It is not sent later, because its code is
  only valid for 10 minutes. The person can ask for a new one.
- With the switch **Under maintenance** on the page **Users**, administrators can close the
  site for a while. Everybody else then sees the page "Under maintenance", which opens the
  site again by itself afterwards. Nobody loses images, and administrators can still log in.
  A line at the top of every page reminds them that the site is closed.
- After 60 minutes without any use, people are logged out. Two minutes before, the page asks
  whether they are still there. To choose another time, set the variable `SESSION_MINUTES`
  (5 to 1440). Everybody has to log in again after 8 hours.
- Logging out ends the session on the server too, so a copy of the cookie is useless. The
  server also deletes the images of that person. The login page does not wait for this, but
  the next login does. Changing a password ends all sessions of that person.
- A password needs at least 8 characters. Common ones, such as `password123`, and the own
  name or email address are refused.
- Everybody can sign up on their own with their name and their email address. They confirm
  the address with a code of six digits that is sent to it, and they are never
  administrators. An address with a `+` is refused, because it is only another way to write
  the same one.
- People who forgot their password can have a code sent to their email address.
- If the password of the first administrator is forgotten, start the application with a new
  `ADMIN_PASSWORD`. The account then gets that password, and `admin` works again.
- Earlier versions had usernames, mostly roll numbers. The accounts are converted when the
  application first starts: the username becomes the name, which people can change on
  **My profile**. An account without an email address cannot log in until an administrator
  adds one on the page **Users**.
- Signing out deletes the person's images and history from the browser, in all tabs.
- The accounts are kept in an SQLite database, `backend/accounts.db`. It holds passwords
  only as salted hashes. Keep this file and the password out of the repository.

### Emails

The codes are sent from a Gmail account. Use one that is only for this project:

1. Turn on 2-Step Verification for the Google account.
2. Create an app password on **https://myaccount.google.com/apppasswords**.
3. Set the environment variables `MAIL_ADDRESS`, with the address of the account, and
   `MAIL_APP_PASSWORD`, with the app password. Never write them into a file of the
   repository.

Without these variables, nobody can sign up on their own, and people who forgot their
password are told to contact the admin. A code is valid for ten minutes and five tries.
The server stores nothing until the code was right, and it limits how many codes it sends:
3 in 15 minutes and 8 a day to one person, 200 a day for one network address, and 400 a day
in total. The page gives the same answer whether there is an account or not. Before a code is
sent, the browser has to solve a small puzzle (**I'm not a robot**), which makes it slow to
ask for many. Changing the password of the Google account ends the app password.

## Online version

The application is also online at **https://image-enhancement-system-lgu.vercel.app**.
Every push to the `main` branch updates it. A few things differ from running it on your
own computer:

- A request can carry at most 4.5 MB there, so files over 4 MB are uploaded as a
  smaller JPG copy. TIFF files over 4 MB must be converted first.
- The server sleeps when nobody uses the site, so the first image after a quiet time
  takes a moment longer. The login page and the start page do not wait for it.
- Several copies of the server can run at the same time, each with its own memory. When
  a copy does not know an image, the browser sends what is needed to make it again.
- The disk of the server is emptied when it sleeps. The SQLite file with the accounts is
  therefore kept in a private Vercel Blob store, which is part of the free plan. After an
  account is deleted, its last session can go on for up to ten minutes. The free plan
  allows 10,000 reads of this file a month, so the server limits how often it reads it.
  It also allows 2,000 saves. Signing up, new passwords by email, and changes on **My
  profile** can use 1,400 of them at most: 500 at once, and 30 more every day. One person
  can change their account 10 times a day.
- Files in the store do not expire. If the limits of a month are used up, the store can be
  closed until 30 days have passed. The accounts and the activity log need far less than the
  1 GB of storage that the free plan has.
- The activity log is a file of its own in the same store. To need fewer saves (400 at
  most), the servers collect new entries in the Runtime Cache of Vercel and save them
  together about every half an hour. The page **Activity** shows both.
- The server has 2 GB of memory, so large images wait for each other. One person can use two
  minutes of computing time in 10 minutes, and 15 minutes a day.

Vercel makes a preview of every other branch. Previews keep their accounts in a file of
their own, so trying something there does not change the real accounts.

To put your own copy online, import the repository in Vercel and set the root
directory to `backend`. Connect a private Blob store to the project, add the environment
variable `ADMIN_PASSWORD`, and deploy again. Without these two, nobody can sign in. So that
students can sign up, also add the two variables from **Emails** above. The server runs in
Singapore; to move it closer to your users, change `regions` in `backend/vercel.json`.

## How to use it

1. Upload an image or open a sample.
2. Choose a technique on the left and adjust its settings on the right.
3. Select **Apply**. The result appears next to the original, with a histogram of each.
4. To apply another technique on top of a result, select **Use as input**.
5. To compare techniques with each other, open **Compare** and pick up to four images.
6. Select **Save** to download the full-size image as PNG, JPG, BMP, or TIFF.

While an image is uploaded or saved, the button fills from left to right and shows the
percentage. For **Apply**, the server cannot tell how far it is, so that button fills by how
long techniques took before, without a number.

Zoom with the mouse wheel and drag to move. Double-click to fit the image again.

Every page has its own address, so the Back button, bookmarks, and links to a page work:

| Address | Page |
|---|---|
| `/` | Workspace |
| `/how-it-works` | How it works |
| `/compare` | Compare |
| `/about` | About |
| `/profile` | My profile |
| `/users`, `/activity` | For administrators |
| `/login`, `/register`, `/forgot-password` | For people who are not logged in |

Somebody who opens such a link and is not logged in gets there after the login. All other
addresses show the page "Page not found".

## How it works: for teaching

The page **How it works** takes one place in the image and shows how the technique gets
from the input values to the result: the pixel values, the kernel or the curve, the
formula, and the calculation written out.

- Click a place in either image, or move by one pixel with the arrow keys.
- **Play** works through 25 pixels one after the other.
- Point at a number in the red frame to see what it is multiplied by.
- Changed settings take effect right away.
- **Present** fills the screen for a projector.

The numbers are the ones the application really used. A test works out every technique at
several places, including the corners, and compares it with the actual result.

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
    explain.py              works out single pixels step by step
    accounts.py             sign-in, users, and administrators
    maintenance.py          closing the site for a while
    passwords.py            which passwords are accepted, and how they are stored
    sessions.py             how long people stay signed in
    codes.py, mail.py       codes that are sent by email
    robots.py               the check "I'm not a robot"
    activity.py             the activity log for administrators
    database.py             the SQLite files, on this computer or online
    limits.py, shared.py    limits that all copies of the server share
    work.py                 limits for memory and computing time
    operations/             one file per group of techniques
    samples/                sample images
    start/                  ready-made files for the start page
    static/                 built interface (generated)
  tests/                    tests for the techniques and the routes, and a load test
  vercel.json               addresses, headers, and settings for the online version
frontend/
  src/
    App.tsx                 which page is shown before and after the login
    address.ts              the address of every page
    project.ts              names of the group and instructors, contact of the admin
    progress.ts             how far uploads and techniques are
    store.ts                application state
    session.ts              who is signed in
    api/                    calls to the Python server
    components/             sign-in, profile, users, viewer, settings, histogram, and more
    components/explain/     the page "How it works"
```

Each technique is described once, in `backend/app/operations`. The interface
builds its settings panel from that description, so a new technique needs no
changes in the frontend. It does need an entry in `FIGURES` in
`backend/app/explain.py`, which describes its calculation. The interface reads the descriptions from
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

To see how many people can use the application at the same time, run the load test. It
takes about a minute:

```bash
cd backend && python tests/load.py
```

It starts a server of its own on this computer, with accounts that are deleted afterwards,
and lets 5, 10, 20, 40, and 80 people upload photos and apply techniques. For each step, it
shows how long the answers took and how many failed. Run it before and after a larger change
to see whether the application became slower. It never uses the online version: that would
use up the limits of the free plan, and the numbers there would be different.

## Changing the interface

This needs Node.js 22 or newer. Run the Python server in one terminal:

```bash
python run.py --no-browser
```

In a second terminal, start the development server, which reloads on every change:

```bash
cd frontend && npm install && npm run dev
```

A new page needs its address in three places: `frontend/src/address.ts`, `PAGES` in
`backend/app/main.py`, and `rewrites` in `backend/vercel.json`. A test compares them.

When you are done, build the interface into `backend/app/static`:

```bash
cd frontend && npm run build
```

## Security

- `backend/vercel.json` sets the headers that protect the pages in the browser. The policy
  allows scripts from this site only, and no other site can show the pages in a frame. If you
  add something from another address, such as a font, it has to be allowed there.
- The answers of the server have their own headers, set in `backend/app/main.py`.
- Every image belongs to the person who uploaded or made it. For all others, administrators
  included, it does not exist, even if they know its id. `ImageStore` in
  `backend/app/store.py` checks this itself, so a new route cannot forget to.
- All values go into SQL as parameters, never as part of the text.
- `backend/app/common-passwords.txt` has the start of the hash of about 8,400 common
  passwords. Most come from the
  [list of Royce Williams](https://gist.github.com/roycewilliams/226886fd01572964e1431ac8afc999ce)
  that Django uses as well.

## Sample images

The samples come from the scikit-image data collection.

| Image | Source | License |
|---|---|---|
| Coffee cup | Rachel Michetti, Pikolo Espresso Bar | CC0 |
| Cat (contrast lowered for this project) | Stefan van der Walt | CC0 |
| Horse (converted to black and white) | Andreas Preuss | CC0 |
| Coins | Brooklyn Museum | No known copyright restrictions |

The background of the pages is a photo of the Lahore Garrison University campus. On the login page
it is shown in six parts, and five of them were processed with this project. A click on a part
fills the whole page with it, until the next click. The complete pictures for that are in
`frontend/src/assets/cover/whole`, and are only loaded when they are needed.
