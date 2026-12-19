# The source text the article bank quotes

`articles.json` quotes the Constitution word for word. This folder is where those words
come from, and how they were got out of the PDF.

## The PDF

`constitution-2081-bhadra.pdf` is the Nepal Law Commission's own edition, the one the chain
links to: नेपालको संविधान, भाद्र २०८१, the Unicode edition on
<https://lawcommission.gov.np/content/13437/the-constitution-of-nepal/>. 183 pages,
3,209,892 bytes, sha256
`5110a034bd4e37d5970a9515a4f9d937614b47509082642542aa3c004d1ff6b4`.

## Why `pdftotext` is not enough for this file

The PDF is typeset in **Preeti**, the legacy non-Unicode Nepali font, and its ToUnicode map
is wrong in a way that loses information: several different glyphs come out as the same
character. `pdffonts` on the file shows `ABCDEE+Preeti`; `pdftotext` on printed page 12
returns

    २२. यातना विरुद्धको िकः (१) पक्राउ परेको वा थुनामा रहेको व्यजक्तलाई शारीरिक वा

where the page reads "हकः" and "व्यक्तिलाई". त, ह, भ and व all land on the same character,
so the text layer cannot be turned back into the printed words. `mutool draw -F txt`,
`pdfminer` and `pdftohtml` all give the same result: it is the font, not the tool.

The Law Commission's English PDF extracts cleanly, but the reel quotes the Nepali text.

## What was done instead

1. Each page was rendered at 300 dpi with `mutool draw -r 300`.
2. Each page was OCR'd with Tesseract 5 and the `nep` model from `tessdata_best`.
3. Each page was then read against the rendered image, and the OCR text corrected where it
   differed. The raw OCR is kept in `ocr-raw/page-NN.txt`, untouched, so every correction
   is visible as a diff against `constitution-2081-bhadra.nep.txt`. Every difference in
   that diff is an OCR error the printed page does not have: `कस्र` for `कसूर`, `प्रत्यक`
   for `प्रत्येक`, `छुवाछुत` for `छुवाछूत`, `सार्वमोमसत्ता` for `सार्वभौमसत्ता`, `ह्वास`
   for `ह्रास`, `शार्त` for `शर्त`, `धाराष्ट्रा` for `धाराद्वारा`, and the article numbers
   the OCR dropped from the left margin.

Two things in the print are worth knowing:

- धारा २६(१) prints "आफ्नो" with a stray mark over the final letter (a leftover from the
  Preeti conversion). The transcription keeps the clean word, which is what the article
  says.
- The print uses an en dash in "सु–सम्बन्ध". No quote in the bank uses a clause with one.

## What is transcribed so far

Printed pages 11–19: **धारा २१ to ४६**, the whole of Part 3 from article 21 on. Articles
16–20 (pages 7–10) are not in the file yet and are listed under `pending` in
`articles.json`.

## What has been checked against the page images

After the first build, eight clauses were read again against their rendered page and compared
word for word with the bank. Two were wrong and are fixed:

| Clause | The page prints | The bank had |
| --- | --- | --- |
| धारा २१(१) | कारबाही | कारवाही |
| धारा ३५(४) | स्वच्छ खानेपानी (no comma) | स्वच्छ, खानेपानी |

These were read against the page and match: धारा २३(२), २७, २८, ३८(१), ४२(२), ४२(३). The
other sixteen quotes agree character for character with an independent Unicode copy of Part 3
as well as with this transcription; where that copy disagrees with the bank (it prints लैंगिक,
निजको नातेदार, तथ्याङ्ग, अपांगता) the page has been read and this transcription is what the
page prints.

धारा २६(१) is the one place the bank differs from the page on purpose: the page prints
"आफ्नो" with a stray mark over the last letter, a leftover from the Preeti conversion, and the
bank keeps the clean word.

## Adding the next article

1. Render the page: `mutool draw -r 300 -o /tmp/p12.png assets/source/constitution-2081-bhadra.pdf 12`
2. OCR it: `TESSDATA_PREFIX=<tessdata with nep> tesseract /tmp/p12.png /tmp/p12 -l nep`
3. Save the raw output as `ocr-raw/page-12.txt`, read the page image, and write the
   corrected text into `constitution-2081-bhadra.nep.txt` under a `# page 12` marker.
4. Add the entry to `articles.json` and run `python3 scripts/verify_articles.py`. It fails
   unless the quote is an exact substring of this file and the reel's law card can set it.
