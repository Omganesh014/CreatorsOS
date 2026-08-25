# YouTube upload idempotency

Publishing is CreatorOS's irreversible side effect. The upload path is designed
to prefer a missed upload over a duplicate video.

## Identity and durable state

Each logical publish has a `video_uploads` record. Its unique identity is
`sha256(run_id + file size + final MP4 bytes)`, so the same run and final
artifact always resolve to the same record. A re-render with different bytes is
an intentional new publish and receives a new record.

The state is separate from the retryable `AgentResult` row and survives worker
crashes and `POST /runs/{run_id}/agents/upload/retry`.

```
not_started -> uploading -> uploaded
                     |
                     v
                   failed
```

`uploaded` is terminal: CreatorOS stores the YouTube video ID, watch URL,
Studio URL, privacy status, and timestamp. Any later retry returns that stored
result without making a YouTube request. `published` is reserved as an
additional terminal-success state for future scheduled publishing support.

## Retry behavior

1. CreatorOS commits an `uploading` claim before calling YouTube.
2. It persists the resumable session URL before sending file bytes.
3. A retry of a terminal upload returns the stored `video_id`.
4. A retry with a stored session probes and resumes the same YouTube session.
5. A failure before a session or video exists remains retryable and can start a
   new session.
6. A concurrent claimant without a persisted session stands down rather than
   racing another worker.
7. A missing or expired stored session fails closed. A `404` or `410` cannot
   prove that YouTube did not finish the upload before the response was lost,
   so CreatorOS returns a prepared draft instead of creating a second video.

The durable state is available at `GET /runs/{run_id}/upload`. Trust
`published: true`, rather than the upload agent result, when answering whether
a video exists on YouTube. A `404` from this endpoint means no upload has been
attempted for the run.

## Operational recovery

For an upload record with `status: failed` and `has_session: true`, inspect
YouTube Studio before any manual recovery. Do not automatically discard its
session or create another upload: the original session may have completed after
the worker lost its response. This conservative behavior prevents duplicate
publishing but requires an explicit operator decision for an expired session.

## Regression coverage

`backend/tests/test_upload_idempotency.py` covers completed-upload retries,
post-upload worker failure, lost final responses, mid-upload resume, pre-video
failures, concurrent attempts, stage-result deletion, distinct re-renders, and
expired-session fail-closed behavior.

Run it from `backend/` with:

```bash
pytest -q tests/test_upload_idempotency.py
```
