---
id: tool-docker
title: Docker
type: tool
cluster: DevOps/Cloud
status: approved
last_reviewed: '2026-12-06'
---
# Docker

## What it is
Docker builds images that package an application with its runtime and dependencies. A container is a running instance of an image. [Docker container guide](https://docs.docker.com/learn/content/what-is-a-container/)

## How to start
Write a Dockerfile for a small app, build an image, and run a container. Publish the app's port for a local smoke test. Use Compose when the app also needs a service such as a database. AdvisorService uses a Dockerfile for its image and Compose to run alongside Qdrant.
