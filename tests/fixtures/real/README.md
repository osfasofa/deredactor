# Real-World Test Fixtures

Place real redacted document images here along with a JSON ground truth file.

## Format

For each test image, create a companion `.json` file with the same name:

```
document_a.png
document_a.json
```

### JSON schema

```json
{
    "description": "Brief description of the document",
    "font": "Times New Roman",
    "font_size": 12,
    "bars": [
        {
            "text": "John Doe",
            "bar_index": 0,
            "notes": "optional notes about this bar"
        }
    ]
}
```

## Sourcing test images

- Self-created: type text in a document, redact with a black bar, export to PNG
- FOIA releases with known unredacted versions
- Legal documents where redacted content was later disclosed
- Any document where you know what's behind the bar
