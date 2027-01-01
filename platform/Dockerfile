FROM node:22-alpine AS web
WORKDIR /app
COPY platform/web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY platform/web/ ./
COPY business/connectors.json /business/connectors.json
COPY business/intent_desk.json /business/intent_desk.json
COPY business/regression.json /business/regression.json
RUN npm run build

FROM maven:3.9-eclipse-temurin-21 AS build
WORKDIR /src/platform/server
COPY platform/server/ ./
COPY business/scenarios.json business/documents.json /src/business/
COPY --from=web /app/dist /src/platform/web/dist
RUN mvn -B package

FROM eclipse-temurin:21-jre
WORKDIR /app
COPY --from=build /src/platform/server/target/reports-8.0.0.jar /app/server.jar
USER 10001
CMD ["java","-jar","/app/server.jar"]
