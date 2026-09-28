"""Safe benchmark errors; never interpolate source text or raw exceptions."""


class BenchmarkError(ValueError):
    pass


class DatasetError(BenchmarkError):
    pass


class ReviewError(BenchmarkError):
    pass


class ArtifactError(BenchmarkError):
    pass
