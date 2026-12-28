# Operator notes

Use [the deployment guide](docs/deployment.md). The verified public target is
`chipiron`, project `chipironchess` (759534873716), region `europe-west1`.
The separate `europe-west2` service is not this target.

Do not use the historical `gcloud run deploy --source .` instruction: it does not
preserve the exact tested image. Build with `Dockerfile.web`, test, then publish
and deploy the immutable digest only after authorization.
