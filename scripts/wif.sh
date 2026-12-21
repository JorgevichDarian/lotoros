#!/usr/bin/env bash
# Conecta GitHub Actions (repo JorgevichDarian/lotoros, rama main) con Google Cloud
# sin claves: federación de identidad + cuenta de servicio lotoros-actions.
# Se corre una sola vez en Cloud Shell. Solo toca el proyecto lotoros-c0308.
set -euo pipefail
P=lotoros-c0308
REPO=JorgevichDarian/lotoros
SA=lotoros-actions@$P.iam.gserviceaccount.com
N=$(gcloud projects describe $P --format='value(projectNumber)')

echo "== Proyecto $P ($N)"
gcloud services enable iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com \
  sheets.googleapis.com drive.googleapis.com firestore.googleapis.com --project $P

gcloud iam service-accounts describe $SA --project $P >/dev/null 2>&1 || \
  gcloud iam service-accounts create lotoros-actions --project $P --display-name "LoToROS GitHub Actions"

gcloud iam workload-identity-pools describe github --location global --project $P >/dev/null 2>&1 || \
  gcloud iam workload-identity-pools create github --location global --project $P --display-name "GitHub Actions"

gcloud iam workload-identity-pools providers describe lotoros-repo --workload-identity-pool github \
  --location global --project $P >/dev/null 2>&1 || \
  gcloud iam workload-identity-pools providers create-oidc lotoros-repo --project $P --location global \
    --workload-identity-pool github --display-name "Repo lotoros" \
    --issuer-uri "https://token.actions.githubusercontent.com" \
    --attribute-mapping "google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
    --attribute-condition "assertion.repository=='$REPO' && assertion.repository_owner_id=='28744156' && assertion.ref=='refs/heads/main'"

gcloud iam service-accounts add-iam-policy-binding $SA --project $P \
  --role roles/iam.workloadIdentityUser \
  --member "principalSet://iam.googleapis.com/projects/$N/locations/global/workloadIdentityPools/github/attribute.repository/$REPO" \
  --condition None >/dev/null

gcloud projects add-iam-policy-binding $P --member "serviceAccount:$SA" \
  --role roles/datastore.user --condition None >/dev/null

echo
echo "== LISTO"
echo "WIF_PROVIDER=projects/$N/locations/global/workloadIdentityPools/github/providers/lotoros-repo"
echo "SERVICE_ACCOUNT=$SA"
