CLUSTER := oncall-lab

# Tests that need Postgres, Redis or RabbitMQ start them with testcontainers on Colima.
export DOCKER_HOST := unix://$(HOME)/.colima/default/docker.sock
export TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE := /var/run/docker.sock

PY_SERVICES := api orders worker provider
# Image tag: the commit, marked -dirty when the working tree has changes.
TAG := $(shell git rev-parse --short HEAD)$(shell test -z "$$(git status --porcelain)" || echo -dirty)

PY_TESTS := contracts $(wildcard shop/provider shop/orders shop/worker shop/api)

.PHONY: test test-orders images deploy load redrive check-1 tools-check runtime-up runtime-down cluster-up cluster-down check-0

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

images: ## Build the shop images and load them into the k3d cluster
	@for s in $(PY_SERVICES); do \
	  docker build -q -f shop/python.Dockerfile --build-arg PACKAGE=$$s -t oncall/$$s:$(TAG) . || exit 1; \
	done
	docker build -q -t oncall/payments:$(TAG) shop/payments
	k3d image import -c $(CLUSTER) $(foreach s,$(PY_SERVICES) payments,oncall/$(s):$(TAG))

deploy: ## Build, import and deploy the shop. Usage: make deploy MSG="why this release"
	@test -n "$(MSG)" || { echo 'usage: make deploy MSG="why this release"'; exit 1; }
	$(MAKE) images
	TAG=$(TAG) ./scripts/deploy.sh "$(MSG)"

load: ## Run steady k6 load against the shop. DURATION=60s by default
	DURATION=$${DURATION:-60s} k6 run loadgen/steady.js

redrive: ## Send dead-lettered messages back to the main queue, after fixing their cause
	kubectl --context k3d-$(CLUSTER) -n shop exec deploy/worker -- python -m worker.redrive

check-1: ## Layer 1 done check: tests pass, and orders reach paid under steady load
	@./scripts/check-layer1.sh
