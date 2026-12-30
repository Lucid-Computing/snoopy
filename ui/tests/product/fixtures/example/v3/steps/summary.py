"""Turn the labels into the numbers the report releases."""

LIMIT = 0.10  # the share of sessions not related to work that both parties agreed to flag


def run(labels):
    sessions = len(labels)
    unsure = sum(1 for r in labels if r["label"] == "abstain")
    not_work = sum(1 for r in labels if r["label"] == "not_work")
    labelled = sessions - unsure
    share = not_work / labelled if labelled else 0.0
    return {
        "sessions": sessions,
        "unsure": unsure,
        "not_work_share": round(share, 3),
        "over_threshold": share > LIMIT,
    }
