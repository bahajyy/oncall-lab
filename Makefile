CLUSTER := oncall-lab

.PHONY: tools-check cluster-up cluster-down check-0

tools-check: ## Check that the required tools are installed
	@./scripts/tools-check.sh

cluster-up: ## Create the local k3d cluster
	k3d cluster create --config platform/k3d/cluster.yaml

cluster-down: ## Delete the local k3d cluster
	k3d cluster delete $(CLUSTER)

check-0: tools-check ## Layer 0 done check: tools installed and all nodes Ready
	@./scripts/check-layer0.sh
