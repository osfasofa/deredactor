# Deredactor — Backlog & Feature Notes

## Pending: Real-World Test Images

**Priority:** High — needed to validate accuracy beyond synthetic tests.

The synthetic fixture generator gives us reproducible tests, but real documents have noise, compression artifacts, inconsistent bars, and font rendering differences that synthetics don't capture. We need real-world fixtures to close that gap.

### Action items
- [ ] Source 3-5 real redacted images with known ground truth
- [ ] Create JSON sidecar files with ground truth for each image
- [ ] Place in `tests/fixtures/real/` following the format in that directory's README
- [ ] Write `test_real_images.py` that runs the pipeline against real fixtures
- [ ] Assess accuracy: does ground truth land in top 5 candidates?

### Ideas for sourcing images
- Self-created: Word/Google Docs → type names → draw black rectangle → export PNG
- FOIA documents where unredacted versions were later released
- Court documents with known parties (names appear elsewhere in the document)
- Any public document where the redacted content was subsequently disclosed

### Notes
- Real images may need font specification since font-classify isn't built yet
- Start with documents that use common fonts (Times New Roman, Arial, Calibri)
- Vary the sources: different scanners, DPIs, compression levels
