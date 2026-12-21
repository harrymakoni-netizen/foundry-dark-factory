# Run Exposure Stage 1

From this directory, build and start the service with Docker.

```sh
docker build -t exposure-stage-1 .
docker run --name exposure-stage-1 -d -e PORT=8080 -p 127.0.0.1:8080:8080 exposure-stage-1
curl --fail http://127.0.0.1:8080/health
```

The service is ready when health returns HTTP 200. It has no runtime network
dependencies. SQLite stores state and completed responses in the container at
`/data/exposure.sqlite3`. Stop and start the same container to keep its data.
Removing the container removes that data. Use a Docker named volume at `/data`
if the state must outlive the container.

The test endpoints are intentionally unauthenticated. Use this Stage 1 service
on an isolated test network or bind the published port to loopback as shown.
