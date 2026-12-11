from common_model.models.event_type import EventType


class FeatureExtractor:

    def __init__(self):





        self.processing_start = {}

        self.waiting_start = {}

        self.setup_start = {}

        self.idle_start = None

        self.failure_detected = None

        self.repair_started = None

        self.last_job_arrival = None





        self.job_workers = {}

        self.failure_worker = None

        self.repair_worker = None



        self.interarrival_times = []



        self.setup_times = []



        self.processing_times = []


        self.waiting_times = []



        self.idle_times = []



        self.fault_response_times = []



        self.repair_times = []


        self.time_between_failures = []


        self.failure_timestamps = []





        self.worker_setup_times = {}

        self.worker_processing_times = {}

        self.worker_fault_response_times = {}

        self.worker_repair_times = {}





        self.worker_observation_counts = {}





        self.state_transitions = []

        self.event_timestamps = []

        self.processing_accumulated = {}
        self.processing_interval_start = {}
        self.processing_interrupted = set()


        self.setup_accumulated = {}
        self.setup_interval_start = {}
        self.setup_interrupted = set()


        self.idle_accumulated = 0.0
        self.idle_interval_start = None
        self.idle_interrupted = False


        self.duration_episode_records = {
            "IDLE": [], "SETUP": [], "PROCESSING": [],
            "FAULTED": [], "REPAIR": [],
        }
        self.processing_episode_metadata = {}
        self.setup_episode_metadata = {}
        self.idle_episode_metadata = None
        self.fault_episode_metadata = None
        self.repair_episode_metadata = None
        self._fault_episode_counter = 0






    @staticmethod
    def _get_worker_id(event):


        worker_id = getattr(
            event,
            "worker_id",
            None,
        )

        if worker_id is None:
            metadata = getattr(event, "metadata", None)
            if isinstance(metadata, dict):
                worker_id = metadata.get("worker_id")

        if worker_id is None:
            return None

        return str(worker_id)



    @staticmethod
    def _append_worker_observation(
        dataset,
        worker_id,
        value,
    ):


        if worker_id is None:

            return

        if value < 0.0:

            return

        if worker_id not in dataset:

            dataset[worker_id] = []

        dataset[worker_id].append(
            float(value)
        )



    def _record_worker_observation(
        self,
        dataset,
        worker_id,
        value,
        observation_type,
    ):


        if worker_id is None:

            return

        self._append_worker_observation(
            dataset,
            worker_id,
            value,
        )

        if worker_id not in self.worker_observation_counts:

            self.worker_observation_counts[
                worker_id
            ] = {}

        counts = self.worker_observation_counts[
            worker_id
        ]

        counts[observation_type] = (
            counts.get(
                observation_type,
                0,
            )
            + 1
        )





    def _append_duration_episode(self, state_name, duration, metadata, end_timestamp):

        if metadata is None:
            return
        try:
            duration = float(duration)
            start_timestamp = float(metadata["start_timestamp"])
            end_timestamp = float(end_timestamp)
        except (KeyError, TypeError, ValueError, OverflowError):
            return
        if duration < 0.0 or end_timestamp < start_timestamp:
            return
        self.duration_episode_records[state_name].append({
            "state": state_name,
            "episode_id": metadata.get("episode_id"),
            "job_id": metadata.get("job_id"),
            "worker_id": metadata.get("worker_id"),
            "start_timestamp": start_timestamp,
            "end_timestamp": end_timestamp,
            "actual_duration": duration,
            "duration_semantics": (
                "active_duration_excluding_fault_repair_interruptions"
                if state_name in {"IDLE", "SETUP", "PROCESSING"}
                else "elapsed_duration"
            ),
        })

    def observe(self, event):


        event_type = event.event_type

        timestamp = float(
            event.timestamp
        )

        self.event_timestamps.append(
            timestamp
        )

        worker_id = self._get_worker_id(
            event
        )





        if event_type == EventType.JOB_ARRIVAL:





            if self.last_job_arrival is not None:

                interarrival_time = (
                    timestamp
                    - self.last_job_arrival
                )

                if interarrival_time >= 0.0:

                    self.interarrival_times.append(
                        interarrival_time
                    )

            self.last_job_arrival = timestamp





            self.waiting_start[
                event.job_id
            ] = timestamp





        elif event_type == EventType.JOB_START:




            self.processing_accumulated[event.job_id] = 0.0
            self.processing_interval_start[event.job_id] = timestamp
            self.processing_interrupted.discard(event.job_id)





            if worker_id is not None:

                self.job_workers[
                    event.job_id
                ] = worker_id

            active_worker = (
                worker_id
                if worker_id is not None
                else self.job_workers.get(
                    event.job_id
                )
            )
            self.processing_episode_metadata[event.job_id] = {
                "episode_id": f"PROCESSING:{event.job_id}:{timestamp}",
                "job_id": event.job_id,
                "worker_id": active_worker,
                "start_timestamp": timestamp,
            }





            if self.idle_interval_start is not None:

                self.idle_accumulated += (
                    timestamp
                    - self.idle_interval_start
                )

            idle_time = self.idle_accumulated

            if idle_time >= 0.0:

                self.idle_times.append(
                    idle_time
                )
                if self.idle_episode_metadata is not None:
                    self._append_duration_episode(
                        "IDLE", idle_time, self.idle_episode_metadata, timestamp
                    )

            self.idle_start = None
            self.idle_episode_metadata = None
            self.idle_accumulated = 0.0
            self.idle_interval_start = None
            self.idle_interrupted = False





            if event.job_id in self.waiting_start:

                start = self.waiting_start.pop(
                    event.job_id
                )

                waiting_time = (
                    timestamp
                    - start
                )

                if waiting_time >= 0.0:

                    self.waiting_times.append(
                        waiting_time
                    )





            self.processing_start[
                event.job_id
            ] = timestamp





            if active_worker is not None:

                self.job_workers[
                    event.job_id
                ] = active_worker





        elif event_type == EventType.SETUP_STARTED:

            self.setup_start[
                event.job_id
            ] = timestamp

            self.setup_accumulated[
                event.job_id
            ] = 0.0

            self.setup_interval_start[
                event.job_id
            ] = timestamp

            self.setup_interrupted.discard(
                event.job_id
            )
            self.setup_episode_metadata[event.job_id] = {
                "episode_id": f"SETUP:{event.job_id}:{timestamp}",
                "job_id": event.job_id,
                "worker_id": worker_id or self.job_workers.get(event.job_id),
                "start_timestamp": timestamp,
            }





            if worker_id is not None:

                self.job_workers[
                    event.job_id
                ] = worker_id





        elif event_type == EventType.SETUP_COMPLETED:

            if event.job_id in self.setup_start:

                start = self.setup_start.pop(
                    event.job_id
                )

                if event.job_id in self.setup_interval_start:

                    setup_time = (
                        self.setup_accumulated.get(
                            event.job_id,
                            0.0,
                        )
                        + (
                            timestamp
                            - self.setup_interval_start[
                                event.job_id
                            ]
                        )
                    )

                else:

                    setup_time = self.setup_accumulated.get(
                        event.job_id,
                        0.0,
                    )

                self.setup_accumulated.pop(
                    event.job_id,
                    None,
                )

                self.setup_interval_start.pop(
                    event.job_id,
                    None,
                )

                self.setup_interrupted.discard(
                    event.job_id
                )

                if setup_time >= 0.0:





                    self.setup_times.append(
                        setup_time
                    )
                    setup_metadata = self.setup_episode_metadata.pop(
                        event.job_id, None
                    )
                    if setup_metadata is not None and setup_metadata.get("worker_id") is None:
                        setup_metadata["worker_id"] = worker_id or self.job_workers.get(event.job_id)
                    self._append_duration_episode(
                        "SETUP", setup_time, setup_metadata, timestamp
                    )





                    active_worker = (
                        worker_id
                        if worker_id is not None
                        else self.job_workers.get(
                            event.job_id
                        )
                    )

                    self._record_worker_observation(
                        self.worker_setup_times,
                        active_worker,
                        setup_time,
                        "setup",
                    )




        elif event_type == EventType.JOB_COMPLETED:





            active_worker = (
                worker_id
                if worker_id is not None
                else self.job_workers.get(
                    event.job_id
                )
            )

            if event.job_id in self.processing_start:

                start = self.processing_start.pop(
                    event.job_id
                )

                if event.job_id in self.processing_interval_start:

                    processing_time = (
                        self.processing_accumulated.get(
                            event.job_id,
                            0.0,
                        )
                        + (
                            timestamp
                            - self.processing_interval_start[
                                event.job_id
                            ]
                        )
                    )

                else:

                    processing_time = self.processing_accumulated.get(
                        event.job_id,
                        0.0,
                    )

                self.processing_accumulated.pop(
                    event.job_id,
                    None,
                )

                self.processing_interval_start.pop(
                    event.job_id,
                    None,
                )

                self.processing_interrupted.discard(
                    event.job_id
                )

                if processing_time >= 0.0:





                    self.processing_times.append(
                        processing_time
                    )
                    processing_metadata = self.processing_episode_metadata.pop(
                        event.job_id, None
                    )
                    if processing_metadata is not None and processing_metadata.get("worker_id") is None:
                        processing_metadata["worker_id"] = active_worker
                    self._append_duration_episode(
                        "PROCESSING", processing_time, processing_metadata, timestamp
                    )





                    self._record_worker_observation(
                        self.worker_processing_times,
                        active_worker,
                        processing_time,
                        "processing",
                    )




            self.idle_start = timestamp
            self.idle_accumulated = 0.0
            self.idle_interval_start = timestamp
            self.idle_interrupted = False
            self.idle_episode_metadata = {
                "episode_id": f"IDLE:{event.job_id}:{timestamp}",
                "job_id": event.job_id,
                "worker_id": None,
                "start_timestamp": timestamp,
            }




            self.job_workers.pop(
                event.job_id,
                None,
            )




            if event.job_id in self.processing_interval_start:
                _start = self.processing_interval_start.pop(event.job_id)
                self.processing_accumulated[event.job_id] = (
                    self.processing_accumulated.get(event.job_id, 0.0)
                    + (event.timestamp - _start)
                )
                self.processing_interrupted.add(event.job_id)
        elif event_type == EventType.FAILURE_DETECTED:





            if event.job_id in self.processing_interval_start:

                start = self.processing_interval_start.pop(
                    event.job_id
                )

                self.processing_accumulated[
                    event.job_id
                ] = (
                    self.processing_accumulated.get(
                        event.job_id,
                        0.0,
                    )
                    + (
                        timestamp
                        - start
                    )
                )

                self.processing_interrupted.add(
                    event.job_id
                )

            if event.job_id in self.setup_interval_start:

                start = self.setup_interval_start.pop(
                    event.job_id
                )

                self.setup_accumulated[
                    event.job_id
                ] = (
                    self.setup_accumulated.get(
                        event.job_id,
                        0.0,
                    )
                    + (
                        timestamp
                        - start
                    )
                )

                self.setup_interrupted.add(
                    event.job_id
                )


            if self.idle_interval_start is not None:

                self.idle_accumulated += (
                    timestamp
                    - self.idle_interval_start
                )

                self.idle_interval_start = None
                self.idle_interrupted = True





            if self.failure_timestamps:

                previous_failure = (
                    self.failure_timestamps[-1]
                )

                time_between_failures = (
                    timestamp
                    - previous_failure
                )

                if time_between_failures >= 0.0:

                    self.time_between_failures.append(
                        time_between_failures
                    )

            self.failure_timestamps.append(
                timestamp
            )

            self.failure_detected = timestamp
            self._fault_episode_counter += 1




            active_worker = (
                worker_id
                if worker_id is not None
                else self.job_workers.get(
                    event.job_id
                )
            )

            self.failure_worker = (
                active_worker
            )
            self.fault_episode_metadata = {
                "episode_id": f"FAULTED:{self._fault_episode_counter}:{timestamp}",
                "job_id": event.job_id,
                "worker_id": active_worker,
                "start_timestamp": timestamp,
            }




        elif event_type == EventType.REPAIR_STARTED:




            active_worker = (
                worker_id
                if worker_id is not None
                else self.failure_worker
            )



            if self.failure_detected is not None:

                fault_response_time = (
                    timestamp
                    - self.failure_detected
                )

                if fault_response_time >= 0.0:





                    self.fault_response_times.append(
                        fault_response_time
                    )
                    self._append_duration_episode(
                        "FAULTED", fault_response_time,
                        self.fault_episode_metadata, timestamp
                    )
                    self.fault_episode_metadata = None





                    self._record_worker_observation(
                        self.worker_fault_response_times,
                        active_worker,
                        fault_response_time,
                        "fault_response",
                    )

                self.failure_detected = None

            self.repair_started = timestamp
            self.repair_episode_metadata = {
                "episode_id": f"REPAIR:{self._fault_episode_counter}:{timestamp}",
                "job_id": event.job_id,
                "worker_id": active_worker,
                "start_timestamp": timestamp,
            }

            self.repair_worker = (
                active_worker
            )




        elif event_type == EventType.REPAIR_COMPLETED:




            if self.processing_interrupted:

                for job_id in list(
                    self.processing_interrupted
                ):

                    self.processing_interval_start[
                        job_id
                    ] = timestamp

                    self.processing_interrupted.discard(
                        job_id
                    )

            if self.setup_interrupted:

                for job_id in list(
                    self.setup_interrupted
                ):

                    self.setup_interval_start[
                        job_id
                    ] = timestamp

                    self.setup_interrupted.discard(
                        job_id
                    )

            if self.idle_interrupted:

                self.idle_interval_start = timestamp
                self.idle_interrupted = False





            active_worker = (
                worker_id
                if worker_id is not None
                else self.repair_worker
            )





            if self.repair_started is not None:

                repair_time = (
                    timestamp
                    - self.repair_started
                )

                if repair_time >= 0.0:





                    self.repair_times.append(
                        repair_time
                    )
                    self._append_duration_episode(
                        "REPAIR", repair_time,
                        self.repair_episode_metadata, timestamp
                    )
                    self.repair_episode_metadata = None





                    self._record_worker_observation(
                        self.worker_repair_times,
                        active_worker,
                        repair_time,
                        "repair",
                    )

                self.repair_started = None

            self.repair_worker = None





    def add_state_transition(
        self,
        previous_state,
        current_state,
    ):


        self.state_transitions.append(
            (
                previous_state,
                current_state,
            )
        )




    def get_worker_setup_times(
        self,
        worker_id=None,
    ):


        if worker_id is None:

            return self.worker_setup_times

        return self.worker_setup_times.get(
            str(worker_id),
            [],
        )



    def get_worker_processing_times(
        self,
        worker_id=None,
    ):


        if worker_id is None:

            return self.worker_processing_times

        return self.worker_processing_times.get(
            str(worker_id),
            [],
        )



    def get_worker_fault_response_times(
        self,
        worker_id=None,
    ):


        if worker_id is None:

            return self.worker_fault_response_times

        return self.worker_fault_response_times.get(
            str(worker_id),
            [],
        )



    def get_worker_repair_times(
        self,
        worker_id=None,
    ):


        if worker_id is None:

            return self.worker_repair_times

        return self.worker_repair_times.get(
            str(worker_id),
            [],
        )



    def get_worker_observation_counts(
        self,
        worker_id=None,
    ):


        if worker_id is None:

            return self.worker_observation_counts

        return self.worker_observation_counts.get(
            str(worker_id),
            {},
        )