package compose

import rego.v1

deny contains msg if {
	some name, service in input.services
	service.privileged == true
	msg := sprintf("Service '%s' runs in privileged mode", [name])
}

deny contains msg if {
	some name, service in input.services
	service.network_mode == "host"
	msg := sprintf("Service '%s' uses host networking", [name])
}

deny contains msg if {
	some name, service in input.services
	some volume in service.volumes
	contains(sprintf("%v", [volume]), "docker.sock")
	msg := sprintf("Service '%s' mounts the Docker socket (it could control the whole host)", [name])
}

deny contains msg if {
	some name, service in input.services
	image := service.image
	not contains(image, ":")
	not contains(image, "@")
	msg := sprintf("Service '%s' uses image '%s' without a version tag", [name, image])
}

deny contains msg if {
	some name, service in input.services
	image := service.image
	endswith(image, ":latest")
	msg := sprintf("Service '%s' uses the 'latest' tag", [name])
}

deny contains msg if {
	some name, service in input.services
	some key, value in service.environment
	is_string(key)
	is_string(value)
	regex.match(`(?i)(password|secret|token|api_?key)`, key)
	not startswith(value, "${")
	msg := sprintf("Service '%s': %s is typed into the file. Read it from a ${VARIABLE} instead", [name, key])
}