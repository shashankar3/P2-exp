class PredictionValidator:














    def __init__(self):





        self.predictions = []





        self.actual_events = []





    def store_predictions(
        self,
        predictions,
    ):




        self.predictions = predictions





    def record_event(
        self,
        event,
    ):





        self.actual_events.append(event)





    def print_summary(self):

        print("\n")
        print("=" * 60)
        print("Prediction Validation")
        print("=" * 60)

        print(f"Predicted States : {len(self.predictions)}")
        print(f"Observed Events  : {len(self.actual_events)}")

        print("\nPredictions")

        for prediction in self.predictions:

            print(prediction)

        print("\nObserved Events")

        for event in self.actual_events:

            print(event)