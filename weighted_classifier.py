"""Decision-time class-weight wrapper for the Step 8 Phase 4 integrated models.

The Step 8 Phase 3 experiments showed that the earthquake classifier's macro-F1
gain comes from applying an optimised per-class decision-weight vector to the
predicted probabilities (a cost-sensitive decision rule), not from plain argmax.

This wrapper exposes the same ``predict`` / ``predict_proba`` interface as the
underlying scikit-learn estimator, so the existing Flask API can serve the
improved model without any change to endpoints or response schemas.

The class-weight vector was derived from out-of-fold predictions on the training
portion only (see STEP8_PHASE3_IMPROVEMENT_REPORT.md); the final chronological
holdout was never used to select it.
"""

import numpy as np


class WeightedDecisionClassifier:
    """Wrap a fitted classifier and re-weight class probabilities at predict time."""

    def __init__(self, model, class_weight_vector):
        self.model = model
        self.class_weight_vector = np.asarray(class_weight_vector, dtype=float)

    @property
    def classes_(self):
        return self.model.classes_

    def __getattr__(self, name):
        # Delegate anything else (feature_importances_, n_features_in_, ...).
        # Guard against being called before __init__/unpickling has populated
        # __dict__ (e.g. pickle probing for __setstate__).
        if name == "model":
            raise AttributeError(name)
        model = self.__dict__.get("model")
        if model is None:
            raise AttributeError(name)
        return getattr(model, name)

    def predict_proba(self, X):
        return self.model.predict_proba(np.asarray(X))

    def predict(self, X):
        proba = self.model.predict_proba(np.asarray(X))
        weighted = proba * self.class_weight_vector
        idx = weighted.argmax(axis=1)
        return self.model.classes_[idx]

    def __repr__(self):
        return (f"WeightedDecisionClassifier({self.model!r}, "
                f"weights={self.class_weight_vector.tolist()})")
