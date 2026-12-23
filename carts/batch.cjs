'use strict';
const {make} = require('./manifest.js');
const {createInterface} = require('node:readline');
const input = createInterface({input: process.stdin, crlfDelay: Infinity});
input.on('line', line => {
  const orders = JSON.parse(line);
  const result = {};
  for (const method of ['fifo','greedy','exact']) result[method] = make(orders, method).csv;
  process.stdout.write(JSON.stringify(result)+'\n');
});
