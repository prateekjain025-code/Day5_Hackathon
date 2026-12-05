#!/usr/bin/env bash
# Deploy to Azure Container Apps + Cosmos DB + Blob Storage + Azure Cache for Redis.
# NOT EXECUTED during the hackathon build (no Azure subscription available). Review names, then run:
#   az login && bash infra/azure_deploy.sh
set -euo pipefail
RG=${RG:-rg-healthcare-graphrag}; LOC=${LOC:-centralindia}; SUF=${SUF:-$RANDOM}
ACR=acrhcgraphrag$SUF; ENV=cae-hcgraphrag; APP=hc-graphrag-api
COSMOS=cosmos-hcgraphrag-$SUF; STG=sthcgraphrag$SUF; REDIS=redis-hcgraphrag-$SUF
az group create -n $RG -l $LOC
az acr create -n $ACR -g $RG --sku Basic --admin-enabled true
az acr build -r $ACR -t hc-graphrag:v1 .
az storage account create -n $STG -g $RG -l $LOC --sku Standard_LRS
az storage container create --account-name $STG -n clinical-docs
az cosmosdb create -n $COSMOS -g $RG --locations regionName=$LOC --capabilities EnableNoSQLVectorSearch
az cosmosdb sql database create -a $COSMOS -g $RG -n graphrag --max-throughput 4000
az redis create -n $REDIS -g $RG -l $LOC --sku Basic --vm-size c0
az containerapp env create -n $ENV -g $RG -l $LOC
COSMOS_EP=$(az cosmosdb show -n $COSMOS -g $RG --query documentEndpoint -o tsv)
COSMOS_KEY=$(az cosmosdb keys list -n $COSMOS -g $RG --query primaryMasterKey -o tsv)
STG_CS=$(az storage account show-connection-string -n $STG -g $RG -o tsv)
REDIS_HOST=$(az redis show -n $REDIS -g $RG --query hostName -o tsv)
REDIS_KEY=$(az redis list-keys -n $REDIS -g $RG --query primaryKey -o tsv)
az containerapp create -n $APP -g $RG --environment $ENV --image $ACR.azurecr.io/hc-graphrag:v1 \
  --registry-server $ACR.azurecr.io --target-port 8000 --ingress external \
  --cpu 2 --memory 4Gi --min-replicas 1 --max-replicas 10 \
  --scale-rule-name http-concurrency --scale-rule-type http --scale-rule-http-concurrency 40 \
  --secrets cosmos-key=$COSMOS_KEY stg-cs="$STG_CS" redis-key=$REDIS_KEY anthropic=${ANTHROPIC_API_KEY:-none} \
  --env-vars COSMOS_ENDPOINT=$COSMOS_EP COSMOS_KEY=secretref:cosmos-key \
             AZURE_STORAGE_CONNECTION_STRING=secretref:stg-cs ANTHROPIC_API_KEY=secretref:anthropic \
             REDIS_URL=rediss://:$REDIS_KEY@$REDIS_HOST:6380
FQDN=$(az containerapp show -n $APP -g $RG --query properties.configuration.ingress.fqdn -o tsv)
echo "LIVE UI + API: https://$FQDN"
echo "Next: put this URL into README.md and CLAUDE.md, then: k6 run -e BASE_URL=https://$FQDN tests/load/k6_stress_test.js"
