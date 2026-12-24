# Kindle News

Every morning this collects recent articles from the feeds in `sources.yml`, builds one EPUB of at most 20 minutes of reading, and emails it to a Kindle.

## Set up

Your passwords only ever go into GitHub's secrets page. Never put them in a file or a chat.

1. **GitHub:** fork this repository, then open its Actions tab and turn workflows on. Or put the files in a new repository, private or public.
2. **Kindle address:** on Amazon, open [Manage Your Content and Devices](https://www.amazon.com/hz/mycd/myx), then Preferences, then Personal Document Settings. Note your Kindle's email address.
3. **Allow your email:** on that same page, add your Gmail address to the Approved Personal Document E-mail List.
4. **Gmail app password:** turn on 2-Step Verification in your Google account, then create a password at [App passwords](https://myaccount.google.com/apppasswords). It lets the job send email without your real password.
5. **Secrets:** in the repository, open Settings, then Secrets and variables, then Actions. Add three secrets: `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` and `KINDLE_EMAIL`.
6. **Test:** open the Actions tab, choose "Kindle issue" and press "Run workflow". The issue should reach your Kindle within a few minutes.

## Change it

- Sources, reading time and articles per source: `sources.yml`. To keep your sources to yourself, see the next section.
- Delivery day and time: the `cron` line in `.github/workflows/kindle-issue.yml`. It tries every hour from 8:23 PM to 4:23 AM, because GitHub can start a job hours late or skip it. Only the first try after midnight that works sends an issue.
- Going weekly: the first lines of `sources.yml` say what to change.

## Keep your sources private

The sources in `sources.yml` are only examples. To use your own without showing them, add one more secret named `SOURCES`:

    record_key: any long random text
    sources:
      - name: Example Magazine
        url: https://example.com/feed/
        skip_titles: ["Newsletter:"]    # optional: leave out titles that start with this
        cut_at: ["Support our work"]    # optional: leave out everything from here on

It replaces the examples. The run logs then show only numbers instead of source names and titles, and `seen.json`, the record of what was already sent, is scrambled with your key. Keep the same key when you change your sources, or some articles may be sent twice. GitHub never shows a saved secret again, so keep a copy of the text.

## Use the cover as the lock screen

On the Kindle, open Settings, then Device Options, and turn on Display Cover (called Show Cover on some models). Open the new issue once, and its cover appears when the Kindle sleeps. The setting is missing on Kindles that show ads on the lock screen.

The cover has the shape of a normal book, so it is as tall as the others in your library. The lock screen is a little wider than that, so the cover is black at the edges to blend into the black bars a Kindle adds. The text stays clear of the edges in case yours crops the cover instead.

## Word hints

Harder English words get a short hint above them the first time they appear in an article. Vietnamese articles are left alone. The hints come from `hints.txt`, one word per line, so you can add, fix or delete words. In `sources.yml`, set `word_hints` to `english`, `vietnamese` or `off`. A hint gives the word's usual meaning, which will sometimes differ from its meaning in that sentence.

## Good to know

- When a feed only has a teaser, the full text is taken from the article's web page if it is open to everyone. Paid posts are not unlocked.
- Posts under 250 words are skipped, so teasers and short notes do not fill the issue. Change `min_words` to allow them.
- Images inside articles are left out.
- Stories mainly about violent crime are left out. The check looks for certain words, so it can miss one or remove one by mistake. Set `skip_crime` to `false` to turn it off.
- No source gets more than two articles in one issue, and sources that have waited longest go first. An article is never sent twice.
- One broken feed does not stop the issue. The Actions log says which feed failed.

## Try it on a computer

    pip install -r requirements.txt
    python make_issue.py

The EPUB appears in `out/`. Nothing is sent without `--send`.

The cover font is Lora, used under the license in `fonts/OFL.txt`.
