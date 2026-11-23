FROM node:22-alpine AS workbench
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
COPY analysis/experiments/shortgame-history-paired-20261121/ /app/analysis/experiments/shortgame-history-paired-20261121/
RUN npm run build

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
