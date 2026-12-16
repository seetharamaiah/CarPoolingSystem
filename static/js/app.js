(function () {
  'use strict';

  // Keep AngularJS available for the project stack, but core forms and controls
  // intentionally work without AngularJS or an external CDN.
  if (window.angular) {
    try {
      angular.module('carpoolApp', []).controller('MainController', ['$scope', function ($scope) {
        $scope.userFilter = '';
      }]);
    } catch (e) { /* Angular is an enhancement, not a dependency for form submission. */ }
  }

  function animateCounters() {
    document.querySelectorAll('[data-count]').forEach(function (el) {
      var target = Number(el.getAttribute('data-count') || 0);
      var start = 0, duration = 850, began = null;
      function step(now) {
        if (!began) began = now;
        var progress = Math.min((now - began) / duration, 1);
        var eased = 1 - Math.pow(1 - progress, 3);
        el.textContent = Math.round(start + (target - start) * eased).toLocaleString('en-IN');
        if (progress < 1) requestAnimationFrame(step);
      }
      requestAnimationFrame(step);
    });
    document.querySelectorAll('[data-money]').forEach(function (el) {
      var target = Number(el.getAttribute('data-money') || 0);
      var start = performance.now(), duration = 900;
      function step(now) {
        var p = Math.min((now - start) / duration, 1);
        var eased = 1 - Math.pow(1 - p, 3);
        el.textContent = '₹' + (target * eased).toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
        if (p < 1) requestAnimationFrame(step);
      }
      requestAnimationFrame(step);
    });
  }

  function setupUserSearch() {
    var input = document.getElementById('userSearch');
    if (!input) return;
    var rows = Array.prototype.slice.call(document.querySelectorAll('.user-row'));
    var empty = document.getElementById('noUserResults');
    input.addEventListener('input', function () {
      var query = input.value.trim().toLowerCase(), visible = 0;
      rows.forEach(function (row) {
        var match = (row.getAttribute('data-search') || '').indexOf(query) !== -1;
        row.hidden = !match;
        if (match) visible++;
      });
      if (empty) empty.hidden = visible !== 0;
    });
  }

  function setupCharts() {
    if (!window.Chart) return;
    var activity = document.getElementById('activityChart');
    if (activity && window.intelliPoolActivity) {
      new Chart(activity, {
        type: 'bar',
        data: {
          labels: ['Your account'],
          datasets: [
            {label: 'Rides offered', data: [window.intelliPoolActivity.rides], backgroundColor: '#5278ff', borderRadius: 9, maxBarThickness: 42},
            {label: 'Bookings made', data: [window.intelliPoolActivity.bookings], backgroundColor: '#9b83f6', borderRadius: 9, maxBarThickness: 42}
          ]
        },
        options: {responsive: true, maintainAspectRatio: false, plugins: {legend: {display: false}, tooltip: {backgroundColor: '#172344', padding: 12}}, scales: {x: {grid: {display: false}, ticks: {color: '#7c89a2'}}, y: {beginAtZero: true, precision: 0, ticks: {stepSize: 1, color: '#7c89a2'}, grid: {color: '#edf0f6'}}}, animation: {duration: 1100, easing: 'easeOutQuart'}}
      });
    }
    var status = document.getElementById('userStatusChart');
    if (status && window.intelliPoolAdmin) {
      new Chart(status, {
        type: 'doughnut',
        data: {labels: ['Active', 'Inactive'], datasets: [{data: [window.intelliPoolAdmin.active, window.intelliPoolAdmin.inactive], backgroundColor: ['#28b98a', '#dce3ee'], borderWidth: 0, hoverOffset: 8}]},
        options: {responsive: true, maintainAspectRatio: false, cutout: '74%', plugins: {legend: {display: false}, tooltip: {backgroundColor: '#172344', padding: 12}}, animation: {animateRotate: true, duration: 1100}}
      });
    }
    var driverEarnings = document.getElementById('driverEarningsChart');
    if (driverEarnings && window.intelliPoolDriver) {
      new Chart(driverEarnings, {
        type: 'bar',
        data: {labels: window.intelliPoolDriver.weeklyLabels, datasets: [{label: 'Earnings (₹)', data: window.intelliPoolDriver.weeklyValues, backgroundColor: '#5278ff', borderRadius: 8, maxBarThickness: 34}]},
        options: {responsive: true, maintainAspectRatio: false, plugins: {legend: {display: false}}, scales: {x: {grid: {display: false}, ticks: {color: '#7c89a2'}}, y: {beginAtZero: true, ticks: {color: '#7c89a2'}, grid: {color: '#edf0f6'}}}}
      });
    }
    var driverMonthly = document.getElementById('driverMonthlyChart');
    if (driverMonthly && window.intelliPoolDriver) {
      new Chart(driverMonthly, {
        type: 'line',
        data: {labels: window.intelliPoolDriver.monthlyLabels, datasets: [{label: 'Earnings (₹)', data: window.intelliPoolDriver.monthlyValues, borderColor: '#9b83f6', backgroundColor: '#9b83f622', fill: true, tension: .35, pointRadius: 3}]},
        options: {responsive: true, maintainAspectRatio: false, plugins: {legend: {display: false}}, scales: {x: {grid: {display: false}, ticks: {color: '#7c89a2'}}, y: {beginAtZero: true, ticks: {color: '#7c89a2'}, grid: {color: '#edf0f6'}}}}
      });
    }
    var driverBooking = document.getElementById('driverBookingChart');
    if (driverBooking && window.intelliPoolDriver) {
      new Chart(driverBooking, {
        type: 'doughnut',
        data: {labels: ['Pending', 'Rejected', 'Completed', 'In progress'], datasets: [{data: [window.intelliPoolDriver.pending, window.intelliPoolDriver.rejected, window.intelliPoolDriver.completed, window.intelliPoolDriver.inProgress], backgroundColor: ['#e6a23c', '#e16d68', '#28b98a', '#9b83f6'], borderWidth: 0, hoverOffset: 8}]},
        options: {responsive: true, maintainAspectRatio: false, cutout: '70%', plugins: {legend: {display: false}}}
      });
    }
    var adminDrivers = document.getElementById('adminDriverBookingsChart');
    if (adminDrivers && window.intelliPoolDriverAdmin) {
      new Chart(adminDrivers, {
        type: 'bar',
        data: {labels: window.intelliPoolDriverAdmin.labels, datasets: [
          {label: 'Pending', data: window.intelliPoolDriverAdmin.pending, backgroundColor: '#e6a23c', borderRadius: 5},
          {label: 'Rejected', data: window.intelliPoolDriverAdmin.rejected, backgroundColor: '#e16d68', borderRadius: 5},
          {label: 'Completed', data: window.intelliPoolDriverAdmin.completed, backgroundColor: '#28b98a', borderRadius: 5},
          {label: 'In progress', data: window.intelliPoolDriverAdmin.inProgress, backgroundColor: '#9b83f6', borderRadius: 5}
        ]},
        options: {indexAxis: 'y', responsive: true, maintainAspectRatio: false, scales: {x: {stacked: true, beginAtZero: true, ticks: {precision: 0}, grid: {color: '#edf0f6'}}, y: {stacked: true, grid: {display: false}}}, plugins: {legend: {position: 'bottom'}}}
      });
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    animateCounters();
    setupUserSearch();
    setupCharts();
    document.querySelectorAll('form').forEach(function (form) {
      form.addEventListener('submit', function () {
        var button = form.querySelector('button[type="submit"]');
        if (button && !form.hasAttribute('data-no-loading')) {
          button.classList.add('is-submitting');
          button.setAttribute('aria-busy', 'true');
        }
      });
    });
  });
})();
