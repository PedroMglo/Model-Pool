# Requests for the Model Pool CLI and MCP

Pick a request below or use a [ready-made JSON file](../README.md#capability-reference). Save **one** JSON block as `request.json` in a private directory. For file examples, substitute grants as described below. Keep the same environment for the CLI and the server.

```sh
model-pool preview < request.json
model-pool analyze < request.json
```

Check the plan and local provider availability before running the second command. For MCP, pass the same object as the value of `request` to `preview`, then to `analyze`. Inspect [status and evidence](../README.md#handling-results). A successful preview checks the plan. It does not decode media, establish model readiness or measure accuracy.

## Text and numbers

### Extract labelled fields

Look for both labels. Keep the source lines to distinguish repeated fields.

```json
{"capabilities":["fields"],"inputs":{"text":"Order: A12\nCity: Porto"}}
```

### Check an invoice

The expected total is EUR 123. Check that the arithmetic was verified before using the amount.

```json
{"capabilities":["invoice"],"inputs":{"invoice_currency":"EUR","text":"Subtotal: 100.00 EUR\nVAT: 23.00 EUR\nTotal: 123.00 EUR"}}
```

### Compare two versions

Inputs are ordered from earlier to later. Check the changed number.

```json
{"capabilities":["compare"],"inputs":{"texts":["Limit: 80","Limit: 85"]}}
```

### Inspect Python

Look for the function named `area`. Inspection reads the source without executing it.

```json
{"capabilities":["inspect_python"],"inputs":{"code":"def area(width, height):\n    return width * height\n"}}
```

### Estimate a rate

Three of four observations were positive. Read the interval alongside the estimate.

```json
{"capabilities":["estimate_rate"],"inputs":{"values":[1,0,1,1]}}
```

## Language and search

For a question over one or more files, use [`ask_sources_v1`](../docs/knowledge.md#questions-over-granted-sources)
with short-lived grants. The local CLI handles these grants for you.

```sh
model-pool ask-sources 'Onde consulto o arquivo A17?' --file examples/knowledge-sample.csv --strategy lexical --require 1 A17 --unique 1
```

Check the source, section and coverage before using an excerpt. For explicit
claims, treat NLI labels as suggestions for review. In the [SciFact
trial](../benchmarks/generic-multimodal-report.md), only 3 of 35 proposed
contradiction citations matched the annotated reference. Check the original
premise and the scope of each claim before reporting a conflict.

### Retrieve by meaning

Review the returned passage against the question.

```json
{"capabilities":["semantic"],"inputs":{"query":"When can I collect my order?","passages":["Pickup starts at noon.","The fee is five euros."]}}
```

### Rank candidates

Use the same candidate set to inspect the ranking. Scores depend on the provider.

```json
{"capabilities":["rerank"],"inputs":{"query":"When can I collect my order?","passages":["Pickup starts at noon.","The fee is five euros."]}}
```

### Embed a passage

Store the representation ID with the vector. To search the same space, embed the question with the query role using the same model.

```json
{"capabilities":["embed"],"inputs":{"texts":["Pickup starts at noon."],"embedding_role":"passage"}}
```

### Score labels

Scores are independent. Review close or uniformly low scores before choosing a label.

```json
{"capabilities":["classify"],"inputs":{"text":"My parcel has not arrived.","labels":["delivery","payment"]}}
```

## Authorized files

Obtain a [short-lived grant](../README.md#file-access) for each file you want to use. For example, run `model-pool grant photo.png --ttl 300` locally. Replace the entire string `PHOTO_PNG` with the returned `file_ref` value inside the JSON quotes. Repeat for other placeholders using the indicated format. Keep the file unchanged. Revoke each grant with `model-pool revoke "$ref"` after use, even on failure. Never commit a populated request.

### Inspect a video stream

Check duration and available streams before selecting a window.

```json
{"capabilities":["media_info"],"file_ref":"CLIP_MP4","inputs":{}}
```

### Locate scene changes

Review the timestamps and sampled frames for the first 30 seconds.

```json
{"capabilities":["analyze_video"],"file_ref":"CLIP_MP4","inputs":{"video_seconds":30}}
```

### Locate objects

Inspect each label and box against the original image.

```json
{"capabilities":["detect_objects"],"file_ref":"PHOTO_PNG","inputs":{}}
```

### Compare an image with a phrase

The English phrase requests a similarity score alongside the vector.

```json
{"capabilities":["embed_image"],"file_ref":"PHOTO_PNG","inputs":{"query":"a red bicycle"}}
```

### Project a phrase into image space

Check the returned representation before searching a matching CLIP index.

```json
{"capabilities":["embed_visual_query"],"language":"en","inputs":{"query":"an orange sailing boat"}}
```

### Find image copy candidates

Use only the matching descriptor for queries. Flat images and repeated patterns can collide.

```json
{"capabilities":["image_signature"],"file_ref":"PHOTO_PNG","inputs":{}}
```

### Locate voice activity

Return intervals in the selected recording. No speaker identification is implied.

```json
{"capabilities":["detect_speech_activity"],"file_ref":"SPEECH_WAV","inputs":{}}
```

### Compare short sounds

Select two complete one-second windows. Use a recording long enough to cover the request.

```json
{"capabilities":["embed_acoustic"],"file_ref":"SPEECH_WAV","inputs":{"media_window_ms":[0,2000],"acoustic_segment_ms":1000,"acoustic_gap_policy":"report"}}
```

### Inspect sparse worksheet cells

Select a bounded part of one XLSX sheet, then follow the returned cursor. Formulas stay inert.

```json
{"capabilities":["read_sheet"],"file_ref":"BOOK_XLSX","inputs":{"sheet_window":{"sheet":1,"first_row":1,"row_count":25}}}
```

### Transcribe speech

Use a Portuguese recording. Check times, names and quantities against the audio.

```json
{"capabilities":["transcribe"],"language":"pt","file_ref":"SPEECH_WAV","inputs":{}}
```

### Extract document structure

Check the text and reconstructed tables against the PDF.

```json
{"capabilities":["analyze_document"],"file_ref":"REPORT_PDF","inputs":{}}
```

### Read a scan

Use an image with printed Portuguese text and the local Portuguese OCR data.

```json
{"capabilities":["ocr"],"file_ref":"SCAN_PNG","inputs":{"ocr_language":"pt"}}
```

### Count PDF pages

Use the page count to bound a subsequent request.

```json
{"capabilities":["count_pages"],"file_ref":"REPORT_PDF","inputs":{}}
```

### Read a PDF page

Pages start at one. Check whether OCR was needed.

```json
{"capabilities":["read_page"],"file_ref":"REPORT_PDF","inputs":{"page":1}}
```

### Sort CSV records

Use a CSV with a numeric column named `price`. Review row numbers in the original file.

```json
{"capabilities":["rows"],"prompt":"Sort rows by price","file_ref":"PRICES_CSV","inputs":{}}
```

### Align two sources

Use distinct grants for two UTF-8 text files, one passage per line. Review suggested matches and unmatched lines in both directions.

```json
{"capabilities":["align"],"file_refs":["LEFT_TXT","RIGHT_TXT"],"inputs":{"alignment_unit":"line"}}
```

