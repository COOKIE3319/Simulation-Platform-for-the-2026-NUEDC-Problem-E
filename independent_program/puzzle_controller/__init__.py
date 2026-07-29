"""Camera-only puzzle controller interface scaffold.

The public controller classes are imported lazily so the vision module can also
be implemented independently and used on constrained MaixPy deployments.
"""

__all__ = ["ControllerConfig", "PuzzleController"]


def __getattr__(name: str):
    if name in __all__:
        from .runner import ControllerConfig, PuzzleController

        return {
            "ControllerConfig": ControllerConfig,
            "PuzzleController": PuzzleController,
        }[name]
    raise AttributeError(name)
