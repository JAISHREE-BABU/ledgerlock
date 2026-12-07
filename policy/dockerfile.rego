package dockerfile

import rego.v1

# Names of build stages, e.g. "builder" in: FROM python:3.12 AS builder
stage_names contains name if {
	some i
	input[i].Cmd == "from"
	count(input[i].Value) >= 3
	lower(input[i].Value[1]) == "as"
	name := input[i].Value[2]
}

# Real base images (references to earlier stages are not images)
base_images contains image if {
	some i
	input[i].Cmd == "from"
	image := input[i].Value[0]
	not image in stage_names
}

deny contains msg if {
	some image in base_images
	not contains(image, ":")
	not contains(image, "@")
	image != "scratch"
	msg := sprintf("Base image '%s' has no version tag. Pin one, for example python:3.12-slim-bookworm", [image])
}

deny contains msg if {
	some image in base_images
	endswith(image, ":latest")
	msg := sprintf("Base image '%s' uses the 'latest' tag. Pin a specific version", [image])
}

# ----- the final image must not run as root -----
last_from := max([i | input[i].Cmd == "from"])

final_stage_users := [u |
	some i
	input[i].Cmd == "user"
	i > last_from
	u := input[i].Value[0]
]

root_names := {"root", "0"}

is_root(user) if user in root_names

is_root(user) if startswith(user, "root:")

is_root(user) if startswith(user, "0:")

deny contains msg if {
	last_from >= 0
	count(final_stage_users) == 0
	msg := "The final image never sets USER, so the container runs as root. Add 'USER 10001'"
}

deny contains msg if {
	count(final_stage_users) > 0
	user := final_stage_users[count(final_stage_users) - 1]
	is_root(user)
	msg := "The final image runs as root. Use a non-root USER"
}

deny contains msg if {
	some i
	input[i].Cmd == "add"
	msg := "ADD is not allowed. Use COPY (ADD can download and unpack files silently)"
}

deny contains msg if {
	count([i | input[i].Cmd == "healthcheck"]) == 0
	msg := "No HEALTHCHECK instruction. Add one so Docker can tell if the app is alive"
}

secret_pattern := `(?i)^[^=]*(password|passwd|secret|token|api_?key)`

deny contains msg if {
	some i
	input[i].Cmd in {"env", "arg"}
	some value in input[i].Value
	regex.match(secret_pattern, value)
	msg := sprintf("%s '%s' looks like a secret baked into the image. Pass secrets at runtime instead", [upper(input[i].Cmd), split(value, "=")[0]])
}

deny contains msg if {
	some i
	input[i].Cmd == "run"
	some command in input[i].Value
	regex.match(`(curl|wget)[^|]*\|\s*(sudo\s+)?(ba|z)?sh`, command)
	msg := "A RUN line pipes a download straight into a shell. Download, verify a checksum, then run it"
}