"""The weightlifting exercise catalog.

Each exercise says exactly what its logged weight means, because "135 lb" on a
dumbbell press (one dumbbell) and on a squat (bar plus plates) are different
amounts, and a pull-up's weight is what's added to the body. Progress is only
ever compared within one exercise.
"""

from dataclasses import dataclass

LIBRARY_VERSION = "exercises-2"


@dataclass(frozen=True)
class Exercise:
    key: str
    name: str
    primary: tuple[str, ...]
    secondary: tuple[str, ...]
    equipment: str  # barbell, dumbbell, or bodyweight
    how_to_log: str

    @property
    def bodyweight(self) -> bool:
        """The logged weight is load added to the body (0 = body weight alone)."""
        return self.equipment == "bodyweight"


_BARBELL = "Log the total weight: the bar plus all plates."

EXERCISES: dict[str, Exercise] = {e.key: e for e in [
    Exercise("squat", "Squat (barbell)", ("Quadriceps", "Glutes"), ("Hamstrings", "Lower back"), "barbell", _BARBELL),
    Exercise("pull_up", "Pull-up", ("Lats", "Upper back"), ("Biceps", "Forearms"), "bodyweight",
             "Log only added weight, such as a belt or vest. 0 means body weight alone."),
    Exercise("nordic_curl", "Nordic curl", ("Hamstrings",), ("Glutes", "Calves"), "bodyweight",
             "Log only added weight. 0 means body weight alone."),
    Exercise("shoulder_press", "Shoulder press (dumbbell)", ("Shoulders",), ("Triceps", "Upper chest"), "dumbbell",
             "Log the weight of one dumbbell."),
    Exercise("row", "Row (barbell)", ("Upper back", "Lats"), ("Biceps", "Lower back"), "barbell", _BARBELL),
    Exercise("bench_press", "Bench press (barbell)", ("Chest",), ("Shoulders", "Triceps"), "barbell", _BARBELL),
    Exercise("romanian_deadlift", "Romanian deadlift (barbell)", ("Hamstrings", "Glutes"), ("Lower back", "Forearms"),
             "barbell", _BARBELL),
    # Home versions, so a plan can be followed with dumbbells or body weight alone.
    Exercise("goblet_squat", "Goblet squat (dumbbell)", ("Quadriceps", "Glutes"), ("Core",), "dumbbell",
             "Log the weight of the one dumbbell you hold."),
    Exercise("dumbbell_rdl", "Romanian deadlift (dumbbell)", ("Hamstrings", "Glutes"), ("Lower back", "Forearms"), "dumbbell",
             "Log the weight of one dumbbell."),
    Exercise("dumbbell_row", "Row (dumbbell)", ("Upper back", "Lats"), ("Biceps",), "dumbbell",
             "Log the weight of one dumbbell."),
    Exercise("push_up", "Push-up", ("Chest",), ("Shoulders", "Triceps"), "bodyweight",
             "Log only added weight. 0 means body weight alone."),
    Exercise("split_squat", "Split squat", ("Quadriceps", "Glutes"), ("Hamstrings",), "bodyweight",
             "Log only added weight. 0 means body weight alone."),
]}
