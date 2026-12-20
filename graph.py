"""Conservative traversal over caregiver-approved relationship facts."""


def paths(facts, subject, maximum_hops=2):
    approved = [fact for fact in facts if fact["approved"] and fact["visible"] and fact["active"]]
    frontier = [(subject.casefold().strip(), [])]
    results = []
    for _ in range(maximum_hops):
        following = []
        for node, path in frontier:
            for fact in approved:
                if fact["subject"].casefold().strip() != node:
                    continue
                new_path = path + [fact]
                results.append(new_path)
                target = fact["object"].casefold().strip()
                if target not in {subject.casefold().strip(), *(edge["subject"].casefold().strip() for edge in new_path)}:
                    following.append((target, new_path))
        frontier = following
    return results
