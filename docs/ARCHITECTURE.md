# Architecture

Andaaz Se is one Python package (`andaaz/`) behind one Lambda handler. The same handler runs in two places:

- **Today, on a laptop:** `python -m andaaz.local_lambda` wraps it in a local API Gateway (HTTP API, payload 2.0) emulator. No AWS account needed.
- **On AWS, when deployed:** the CDK app (`infra/`) or the SAM template (`template.yaml`) puts the same handler behind Amazon API Gateway, with DynamoDB, CloudWatch, SNS and Budgets around it.

Image copies of every diagram, for slides and the demo video, are in [docs/architecture/](architecture/) as SVG (sharp at any size), PNG and JPG. `overview.*` is the README diagram. To download one on GitHub, open the file and press the download button (top right of the file view).

Colour key used in every diagram below:

| Colour | Meaning |
| --- | --- |
| 🟩 green | runs today, on a laptop or in CI |
| 🟧 orange, dashed | defined in CDK / SAM and checked in CI (`cdk synth`, `sam validate`), not yet deployed |
| ⬜ grey, dotted | optional, switched off by default |

## 1. Request path: from a video link, recording or typed recipe to a measured recipe

```mermaid
flowchart LR
  classDef today fill:#e6f4ea,stroke:#2e7d32,color:#111
  classDef ready fill:#fff4e5,stroke:#ef6c00,stroke-dasharray:6 4,color:#111
  classDef off fill:#f4f4f4,stroke:#999,stroke-dasharray:2 3,color:#555

  UI["Browser<br/>web/index.html<br/>watch page, cook mode, print to PDF<br/>katori size + step edits in localStorage<br/>video + voice recordings in IndexedDB<br/>sound-wave player for voice notes"]:::today

  subgraph entry ["Entry: same API Gateway v2 event either way"]
    LOC["local_lambda.py<br/>HTTP API emulator, :3000<br/>10 MB / 6 MB / 29 s limits"]:::today
    APIGW["Amazon API Gateway<br/>HTTP API, 5 req/s, burst 10, CORS"]:::ready
  end

  subgraph fn ["AWS Lambda: andaaz.handlers.api (Python 3.12, 512 MB, 29 s, X-Ray)"]
    H["Handler<br/>serves index.html + routes /api/*<br/>Powertools Logger + EMF Metrics"]:::today
    R["api.py router<br/>validation, size limits<br/>errors as {error, code, request_id}"]:::today

    subgraph ingest ["1. Get a timed Hindi transcript"]
      YT["youtube.py + yt-dlp<br/>Hindi captions only (a few KB),<br/>never the video"]:::today
      VTT["Uploaded .vtt<br/>(if YouTube refuses)"]:::today
      TXT["Recipe typed in Hindi<br/>each sentence = one line<br/>(no speech-to-text, Lambda too)"]:::today
      REC["Recorded or uploaded video / voice note<br/>mp3, m4a, wav, ogg, WhatsApp .opus<br/>ffmpeg → faster-whisper 'small'<br/>kitchen-word prompt (laptop only)"]:::today
      TR["Amazon Transcribe hi-IN<br/>(the AWS path for recordings)"]:::off
      CAP["captions.py<br/>timed segments"]:::today
    end

    subgraph parse ["2. Turn speech into grams (plain code, no AI)"]
      RULES["rules.py + ingredients.py<br/>Hindi amount parser<br/>सवा / पौने, spoon forms, 'या' options<br/>misheard numbers ('तो कप' → दो कप)<br/>data/lexicon.json"]:::today
      UNITS["units.py + data/units.json<br/>katori, mutthi, chutki, cup → g / ml<br/>per-ingredient density, sourced"]:::today
      FUS["fusion.py<br/>high / medium / low confidence"]:::today
    end

    subgraph enrich ["3. Make it cookable"]
      METH["method.py<br/>readable steps हिंदी + English (rules)<br/>familiar commands (डालो, मिलाओ) = steps<br/>repeats merged, cook's words kept<br/>⏱ time, 🔥 heat, 👀 cue"]:::today
      ASSIST["assist.py<br/>caption-fix flags, 3-tap questions,<br/>typical ranges from data/priors.json"]:::today
      TRL["Amazon Translate or Bedrock<br/>ANDAAZ_TRANSLATE, falls back to rules"]:::off
    end
  end

  subgraph store ["Recipe store (service.py)"]
    DISK[("Folder out/api/<br/>(laptop) or /tmp (Lambda)")]:::today
    DDB[("Amazon DynamoDB<br/>Recipes, on demand<br/>Get / Put / Scan only")]:::ready
  end

  UI -->|"POST /api/recipes<br/>{url}, {vtt} or {text}"| LOC
  UI -.->|HTTPS| APIGW
  LOC --> H
  APIGW -.-> H
  H --> R
  R --> YT & VTT & TXT
  R -->|"POST /api/videos<br/>video or audio"| REC
  R -.-> TR
  YT --> CAP
  VTT --> CAP
  TXT --> CAP
  REC --> CAP
  TR -.-> CAP
  CAP --> RULES --> UNITS --> FUS
  FUS --> METH --> ASSIST
  METH -.-> TRL
  ASSIST --> DISK
  ASSIST -.->|"ANDAAZ_TABLE set"| DDB
  R -->|"POST /api/recipes/:id/captions<br/>edits → rebuild"| CAP
```

What each request does:

| Route | Path through the diagram |
| --- | --- |
| `POST /api/recipes` `{url}` | yt-dlp fetches Hindi captions → parser → units → confidence → method → store |
| `POST /api/recipes` `{text}` | a recipe typed in Hindi: each sentence becomes one line, then the same parser → units → confidence → method → store (works on Lambda too, no speech-to-text) |
| `POST /api/recipes` `{vtt}` | same, starting from the uploaded captions |
| `POST /api/videos` | a video or a voice note (mp3, m4a, wav, ogg, WhatsApp .opus): ffmpeg + Whisper on the laptop; on Lambda it answers 501 with help until Transcribe is enabled |
| `POST /api/recipes/<id>/captions` | applies your caption fixes to the stored transcript and rebuilds the recipe |
| `GET /api/accuracy` | returns `data/eval_summary.json` (section 3) |

## 2. Operations: logs, metrics, alarms, cost

```mermaid
flowchart LR
  classDef today fill:#e6f4ea,stroke:#2e7d32,color:#111
  classDef ready fill:#fff4e5,stroke:#ef6c00,stroke-dasharray:6 4,color:#111

  H["Lambda handler<br/>Powertools for AWS Lambda"]:::today
  OUT["Console today<br/>START / END / REPORT,<br/>JSON logs with Lambda context,<br/>EMF: RecipesCreated, IngredientsFound,<br/>AmountsGiven, CaptionFixes"]:::today
  CWL["Amazon CloudWatch Logs<br/>7-day retention"]:::ready
  CWM["CloudWatch Metrics<br/>AndaazSe namespace"]:::ready
  XR["AWS X-Ray<br/>traces"]:::ready
  AL["4 CloudWatch alarms<br/>Lambda errors, throttles,<br/>p95 > 20 s, API 5xx"]:::ready
  DASH["CloudWatch dashboard<br/>requests, latency, alarms,<br/>Logs Insights recipe query"]:::ready
  SNS["Amazon SNS<br/>e-mail alerts"]:::ready
  BUD["AWS Budgets<br/>$5 / month, alert at 50%"]:::ready

  H --> OUT
  H -.-> CWL & XR
  CWL -.->|EMF| CWM
  CWM -.-> AL & DASH
  AL -.-> SNS
  BUD -.-> SNS
```

## 3. Offline evaluation and the research CLI

The web app answers in seconds from captions. The command-line pipeline (`andaaz/pipeline.py`) is where the heavier, account-only parts live, and where accuracy is measured.

```mermaid
flowchart LR
  classDef today fill:#e6f4ea,stroke:#2e7d32,color:#111
  classDef off fill:#f4f4f4,stroke:#999,stroke-dasharray:2 3,color:#555

  CLIP["Clip or captions<br/>python -m andaaz.pipeline"]:::today
  W["Whisper / captions<br/>(--no-aws works offline)"]:::today
  S3[("Amazon S3<br/>clips, 7-day expiry")]:::off
  RK["Amazon Rekognition Video<br/>labels + on-screen text"]:::off
  BR["Bedrock engine<br/>Nova Lite / Voxtral<br/>(blocked on our accounts)"]:::off
  P["Same parser + units + fusion"]:::today
  LAB[("data/labels/<br/>hand-labelled amounts,<br/>held-out split")]:::today
  EV["eval.py, ablation.py,<br/>corpus_eval.py"]:::today
  WR[("366 written Hindi recipes<br/>Archana's Kitchen, CC BY 4.0")]:::today
  ME["method_eval.py<br/>step actions vs English:<br/>93% precision, 95% recall"]:::today
  DOC["docs/EVALUATION.md"]:::today
  SUM[("data/eval_summary.json")]:::today
  PAGE["How it works page<br/>GET /api/accuracy"]:::today

  CLIP --> W --> P
  CLIP -.-> S3 -.-> RK -.-> P
  CLIP -.-> BR -.-> P
  P --> EV
  LAB --> EV --> SUM --> PAGE
  WR --> ME --> DOC
```

## 4. Build and deploy

```mermaid
flowchart LR
  classDef today fill:#e6f4ea,stroke:#2e7d32,color:#111
  classDef ready fill:#fff4e5,stroke:#ef6c00,stroke-dasharray:6 4,color:#111

  GIT["git push"]:::today
  subgraph ci ["GitHub Actions CI (every push)"]
    LINT["ruff + pytest<br/>113 tests, Python matrix"]:::today
    PKG["infra/build_lambda.py<br/>Lambda zip, no Docker"]:::today
    SMOKE["Smoke test: packaged handler<br/>answers a real API Gateway event"]:::today
    SYN["AWS CDK synth + infra tests<br/>(least-privilege IAM asserted)"]:::today
    SAM["AWS SAM validate --lint<br/>(offline, no credentials)"]:::today
    ART[("CloudFormation template<br/>kept as a build artifact")]:::today
  end
  DEP["scripts/deploy.sh in CloudShell<br/>cdk deploy (Free plan services only)"]:::ready
  CFN["AWS CloudFormation stack<br/>API Gateway, Lambda, DynamoDB, S3,<br/>CloudWatch, SNS, Budgets"]:::ready

  GIT --> LINT & PKG
  PKG --> SMOKE
  PKG --> SYN --> ART
  GIT --> SAM
  ART -.-> DEP -.-> CFN
```

## Why it is built this way

- **One handler, two hosts.** `andaaz/api.py` is shared by the local server, the local Lambda emulator and real Lambda, so the demo on a laptop is the code that would run on AWS.
- **No AI for numbers.** Grams come from `rules.py` and `units.py` with a sourced table, so every amount can be traced to a phrase, a timestamp and a units entry, and is covered by tests.
- **Captions, not video.** The YouTube path downloads a few KB of captions, which keeps Lambda well inside 29 s and 512 MB and works on slow connections.
- **Free plan only.** Every resource in the stack is on the AWS Free plan list, and the budget alarm catches surprises.
- **Honest switches.** Transcribe, Translate and Bedrock are wired in behind environment variables with plain-code fallbacks, so the app never breaks when an AWS service isn't enabled on the account.
