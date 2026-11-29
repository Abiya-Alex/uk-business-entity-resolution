"""Read-only search workload using private local canonical records."""
import csv
import os
import random

from locust import HttpUser, between, task


class BusinessUser(HttpUser):
    wait_time = between(0.2, 0.8)

    def on_start(self):
        with open(os.environ['PHASE_E_QUERY_FILE'], encoding='utf-8-sig', newline='') as file:
            self.records = [r for r in csv.DictReader(file) if len(r['postcode']) >= 3 and r['name'].strip()]
        self.rng = random.Random(42 + id(self))

    @task(9)
    def search(self):
        row = self.rng.choice(self.records)
        self.client.get('/business',params={'name':row['name'][:200],'postcode':row['postcode'][:20],'limit':20},name='/business')

    @task(1)
    def health(self):
        self.client.get('/health',name='/health')
