package k8s

import rego.v1

is_deployment if input.kind == "Deployment"

containers contains c if {
	is_deployment
	some c in input.spec.template.spec.containers
}

pod_sc := object.get(input, ["spec", "template", "spec", "securityContext"], {})

# A container setting wins; otherwise the pod-level setting applies.
effective_non_root(c) := object.get(c, ["securityContext", "runAsNonRoot"], object.get(pod_sc, "runAsNonRoot", false))

deny contains msg if {
	some c in containers
	effective_non_root(c) != true
	msg := sprintf("Container '%s' must set runAsNonRoot: true", [c.name])
}

deny contains msg if {
	some c in containers
	object.get(c, ["securityContext", "privileged"], false) == true
	msg := sprintf("Container '%s' must not be privileged", [c.name])
}

deny contains msg if {
	some c in containers
	object.get(c, ["securityContext", "allowPrivilegeEscalation"], true) != false
	msg := sprintf("Container '%s' must set allowPrivilegeEscalation: false", [c.name])
}

deny contains msg if {
	some c in containers
	object.get(c, ["securityContext", "readOnlyRootFilesystem"], false) != true
	msg := sprintf("Container '%s' must set readOnlyRootFilesystem: true", [c.name])
}

deny contains msg if {
	some c in containers
	not "ALL" in object.get(c, ["securityContext", "capabilities", "drop"], [])
	msg := sprintf("Container '%s' must drop ALL capabilities", [c.name])
}

deny contains msg if {
	some c in containers
	not contains(c.image, ":")
	not contains(c.image, "@")
	msg := sprintf("Container '%s' image '%s' has no version tag", [c.name, c.image])
}

deny contains msg if {
	some c in containers
	endswith(c.image, ":latest")
	msg := sprintf("Container '%s' uses the 'latest' tag", [c.name])
}

deny contains msg if {
	some c in containers
	some resource in ["cpu", "memory"]
	not object.get(c, ["resources", "limits", resource], false)
	msg := sprintf("Container '%s' needs a %s limit", [c.name, resource])
}

deny contains msg if {
	some c in containers
	not c.readinessProbe
	msg := sprintf("Container '%s' needs a readinessProbe", [c.name])
}

deny contains msg if {
	some c in containers
	not c.livenessProbe
	msg := sprintf("Container '%s' needs a livenessProbe", [c.name])
}

deny contains msg if {
	is_deployment
	input.spec.template.spec.hostNetwork == true
	msg := "The pod must not use hostNetwork"
}