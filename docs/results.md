test = features.iloc[split:].copy()
test["pred"] = pred_test
test.groupby("label")["pred"].mean().round(3)