# ML Services

This folder contains the machine-learning and data-ingestion services used by the Industry Readiness Platform.

| Service | Purpose |
|---|---|
| [Scraper](./Scraper/README.md) | Collects IT job postings from configured sources, classifies them into career clusters, extracts skills, and streams results to the backend over gRPC. |
| [AdvisorService](./AdvisorService/README.md) | Provides career advice, knowledge retrieval, CV comparison, curriculum guidance, memory support, and live market-data responses over gRPC and REST/SSE. |

The Docker Compose configuration in this folder also runs:

- **Qdrant**, the vector database used for Advisor knowledge and memory.
- **Ollama**, for optional local embeddings and chat models.

The normal flow is:

```text
Backend -> Scraper       Collect and classify job postings
Backend -> Advisor       Ask advice or compare CVs
Advisor -> Backend       Read analytics and jobs through the internal market-data gRPC service
```

Run the ML stack from this folder with the repository secrets file:

```powershell
docker compose --env-file ..\secrets.txt up --build -d
```

See [Scraper](./Scraper/README.md) and [AdvisorService](./AdvisorService/README.md) for service-specific configuration, APIs, and troubleshooting.