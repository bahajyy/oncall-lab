CLUSTER := oncall-lab

# Tests that need Postgres, Redis or RabbitMQ start them with testcontainers on Colima.
export DOCKER_HOST := unix://$(HOME)/.colima/default/docker.sock
export TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE := /var/run/docker.sock

PY_TESTS := contracts $(wildcard shop/provider shop/orders shop/worker shop/api)

.PHONY: test test-orders tools-check runtime-up runtime-down cluster-up cluster-down check-0

tools-check: ## Check that the required tools are installed
	@./scripts/tools-check.sh

runtime-up: ## Start the container runtime as a native Apple Silicon VM
	colima start --arch aarch64 --vm-type vz --mount-type virtiofs --cpu 6 --memory 8 --disk 60

runtime-down: ## Stop the container runtime
	colima stop

cluster-up: ## Create the local k3d cluster
	k3d cluster create --config platform/k3d/cluster.yaml

cluster-down: ## Delete the local k3d cluster
	k3d cluster delete $(CLUSTER)

check-0: tools-check ## Layer 0 done check: tools installed and all nodes Ready
	@./scripts/check-layer0.sh

test: ## Run every unit and contract test
	uv run pytest $(PY_TESTS) -q
	@if [ -x shop/payments/gradlew ]; then cd shop/payments && ./gradlew test -q; fi

test-orders: ## Run the orders tests (needs Colima for testcontainers)
	uv run pytest shop/orders -q
