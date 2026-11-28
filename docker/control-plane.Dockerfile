FROM node:22-alpine AS workbench
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
COPY analysis/experiments/queryquota-v1/ /app/analysis/experiments/queryquota-v1/
COPY contracts/context-eval/ /app/contracts/context-eval/
COPY analysis/experiments/shortgame-history-paired-20261121/ /app/analysis/experiments/shortgame-history-paired-20261121/
COPY analysis/experiments/context-v1-cards/ /app/analysis/experiments/context-v1-cards/
COPY analysis/experiments/context-v1-support/ /app/analysis/experiments/context-v1-support/
COPY analysis/experiments/context-v1-support-bundles/ /app/analysis/experiments/context-v1-support-bundles/
RUN npm run build

FROM python:3.11-slim AS context-workbench
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir Flask==3.1.2 openai==2.29.0
COPY --from=workbench /app/frontend/dist/ frontend/dist/
COPY context_eval/ context_eval/
COPY llm_client.py ./
COPY scripts/context_workbench.py scripts/
EXPOSE 8091
ENTRYPOINT ["python","scripts/context_workbench.py","--host","0.0.0.0","--runs-dir","/data"]

FROM maven:3.9.11-eclipse-temurin-21 AS build
WORKDIR /build
COPY control-plane/pom.xml pom.xml
RUN mvn -B -q dependency:go-offline
COPY control-plane/src src
COPY --from=workbench /app/analysis/experiments/shortgame-history-paired-20261121/ /analysis/experiments/shortgame-history-paired-20261121/
COPY --from=workbench /app/frontend/dist/ src/main/resources/static/
RUN mvn -B -q -DskipTests package

FROM eclipse-temurin:21-jre
WORKDIR /app
COPY --from=build /build/target/*.jar app.jar
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "app.jar"]
