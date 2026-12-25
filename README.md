<h1 align="center">Kindle News</h1>

<p align="center">Your favorite sites, as one short daily issue on your Kindle.</p>

<p align="center"><picture><img src="docs/preview.png" alt="Two Kindles: one shows the daily cover with a large date and headlines, the other an article with small word hints above two words" width="640"></picture></p>

<p align="center"><sub>The cover on the lock screen, and an article with word hints</sub></p>

## What you get

| Feature | What it means for you |
| --- | --- |
| **A short daily read** | About 20 minutes at most, sent overnight |
| **Full articles** | Not just teasers, where the site allows it |
| **Pictures** | In black and white, with their descriptions |
| **A new cover every day** | The date and headlines, also on your lock screen |
| **Word hints** | Simple meanings above harder English words |
| **No repeats** | Each article is sent once, and sources take turns |
| **Private sources** | Your list can stay hidden, even in a public repository |

It runs free on GitHub Actions, so you don't need a server or a computer that stays on.

## Set up

You need a GitHub account, a Gmail account and a Kindle that is registered with Amazon. A separate Gmail account just for sending is a good idea. Passwords only ever go into GitHub's secrets page. Never put them in a file.

1. **Copy the project.** Fork this repository. In your fork, delete `seen.json`, which is the record of what the original has sent. Then open the Actions tab and turn workflows on, including the one called "Kindle issue".
2. **Find your Kindle's email address.** On Amazon, open [Manage Your Content and Devices](https://www.amazon.com/hz/mycd/myx), then Preferences, then Personal Document Settings.
3. **Allow your Gmail address.** On that same page, add it to the Approved Personal Document E-mail List. If you skip this, Amazon will not deliver the issues.
4. **Create a Gmail app password.** Turn on 2-Step Verification in your Google account, then create one at [App passwords](https://myaccount.google.com/apppasswords). It lets the job send email without your real password.
5. **Add three secrets.** In your repository, open Settings, then Secrets and variables, then Actions:

   | Secret | Value |
   | --- | --- |
   | `GMAIL_ADDRESS` | the Gmail address that sends the issues |
   | `GMAIL_APP_PASSWORD` | the app password from step 4 |
   | `KINDLE_EMAIL` | your Kindle's address from step 2 |

6. **Choose your sources and time zone.** See the next two sections.
7. **Test it.** In the Actions tab, open "Kindle issue" and press "Run workflow". The issue should reach your Kindle within a few minutes. To test only the sources, their pictures and the Gmail sign-in, tick "Only test the sources, pictures and email sign-in, send nothing" before you run it.

## Choose your sources

The sources in `sources.yml` are examples. Each one needs a name and the address of its RSS or Atom feed:

    sources:
      - name: Example Magazine
        url: https://example.com/feed/
        skip_titles: ["Newsletter:"]    # optional: skip articles whose title starts with this
        cut_at: ["Support our work"]    # optional: leave out everything from this text on
        skip_endings: ["Read more"]    # optional: skip posts that end with this, because the rest is for paying readers

### Keep them private

To use your own list without showing it, add a fourth secret named `SOURCES`. It replaces the examples and looks the same, with one extra line at the top:

    record_key: any long random text
    sources:
      - name: Example Magazine
        url: https://example.com/feed/

The run logs then show numbers instead of source names and titles, and `seen.json` is scrambled with your key. Three things to know:

- Keep the same key when you change your sources, or some articles may be sent twice.
- You can add a `settings:` part to the secret too. Those settings replace the ones in `sources.yml`.
- GitHub never shows a saved secret again, so keep your own copy of the text.

## Change the settings

These are at the top of `sources.yml`:

| Setting | What it does |
| --- | --- |
| `title` | the name of the issue on your Kindle |
| `timezone` | decides the date of each issue; [change it in the workflow file too](#when-it-arrives) |
| `max_minutes`, `words_per_minute` | how long an issue can be |
| `min_words` | skips articles shorter than this |
| `max_per_source` | the most articles one source can have in an issue |
| `max_age_days` | how old an article can be |
| `word_hints` | `true` shows simple meanings above harder English words |
| `images` | `true` adds the pictures from the articles |
| `skip_crime` | `true` leaves out stories that are mainly about violent crime |
| `skip_religion` | `true` leaves out stories that are mainly about religion or spirituality |

**Weekly instead of daily:** the first lines of `sources.yml` say what to change.

## When it arrives

The issue is sent after midnight, and the aim is before 5 AM. GitHub often starts scheduled jobs hours late or skips them, so the job tries every 15 minutes from 7 PM to 7 AM:

- A run that starts in the evening waits until midnight.
- The first run after midnight sends the issue. The others see that it was sent and do nothing.
- If GitHub starts nothing all night, the issue is late or missing. You can then start it by hand.

**Public or private:** waiting is free in a public repository. In a private one it uses up your free monthly minutes, so there only runs from 11:30 PM on wait, and a late issue is more likely.

**Your time zone:** change it in three places: `timezone` in `sources.yml`, and `timezone` and `TZ` in `.github/workflows/kindle-issue.yml`.

**Start it by hand:** in the Actions tab, open "Kindle issue" and press "Run workflow". Tick "Do nothing if today's issue was already sent" to avoid a second issue on the same day.

## Use the cover as the lock screen

On the Kindle, open Settings, then Device Options, and turn on Display Cover (called Show Cover on some models). Open the new issue once, and its cover appears when the Kindle sleeps. Kindles that show ads on the lock screen don't have this setting.

## Good to know

- If a feed only has a teaser, the full text is taken from the article's web page. Paywalled articles are not unlocked, and some sites refuse automated readers.
- Pictures are sized for a Paperwhite. If the feed leaves some out, the job looks for them on the article's web page. One that cannot be loaded is left out.
- Word hints come from `hints.txt`, a hand-written list that you can edit. A hint gives the usual meaning of a word, which may not fit every sentence. Vietnamese articles get no hints.
- The topic filters look for certain words in English and Vietnamese, so they can miss a story or remove one by mistake.
- If one feed is broken, the issue is still made from the others. The run log in the Actions tab shows which one failed.
- The issues are for your own reading. The articles belong to their publishers, so please don't share the EPUBs.

## Try it on a computer

You need Python 3.13.

    pip install -r requirements.txt
    python make_issue.py

The EPUB appears in `out/`. Nothing is sent.

## License

The code is free to use, change and share under the MIT license in `LICENSE`. It was written with Claude. The cover font, Lora, has its own license in `fonts/OFL.txt`.
