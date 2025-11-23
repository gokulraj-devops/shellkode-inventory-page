document.addEventListener("DOMContentLoaded", function() {
    const credentialsForm = document.getElementById("credentials-form");
    const step1 = document.getElementById("step1");
    const step2 = document.getElementById("step2");
    const step3 = document.getElementById("step3");
    const loginBtn = document.getElementById("login-btn");
    const loginStatus = document.getElementById("login-status");
    const servicesList = document.getElementById("services-list");
    const errorContainer = document.getElementById("error-container");
    const errorMessage = document.getElementById("error-message");
    const progressBarContainer = document.getElementById("progress-bar-container");
    const progressFill = document.getElementById("progress-fill");
    const progressText = document.getElementById("progress-text");
    const newReportBtn = document.getElementById("new-report-btn");
    
    let currentJobId = null;
    let statusCheckInterval = null;
    let services = [];
    let storedCredentials = {};

    // Step 1: Handle credentials form submission
    credentialsForm.addEventListener("submit", function(event) {
        event.preventDefault();
        
        const loginMethod = document.getElementById("login-method").value;
        const region = document.getElementById("region").value;
        const accessKey = document.getElementById("access-key").value;
        const secretKey = document.getElementById("secret-key").value;
        const ssoAccessKey = document.getElementById("sso-access-key").value;
        const ssoSecretKey = document.getElementById("sso-secret-key").value;
        const ssoSessionToken = document.getElementById("sso-session-token").value;

        storedCredentials = { 
            loginMethod, 
            region, 
            accessKey, 
            secretKey, 
            ssoAccessKey, 
            ssoSecretKey, 
            ssoSessionToken 
        };
        
        loginBtn.disabled = true;
        loginBtn.textContent = "Logging in...";
        loginStatus.style.display = "block";
        loginStatus.className = "status-message status-loading";
        
        if (loginMethod === 'sso') {
            loginStatus.textContent = "Validating AWS SSO temporary credentials...";
        } else {
            loginStatus.textContent = "Validating credentials and configuring AWS CLI...";
        }

        const formData = new FormData();
        formData.append("login_method", loginMethod);
        formData.append("region", region);
        
        if (loginMethod === 'sso') {
            formData.append("sso_access_key", ssoAccessKey);
            formData.append("sso_secret_key", ssoSecretKey);
            formData.append("sso_session_token", ssoSessionToken);
        } else {
            formData.append("access_key", accessKey);
            formData.append("secret_key", secretKey);
        }

        fetch("/validate_and_configure", {
            method: "POST",
            body: formData
        })
        .then(response => response.json())
        .then(data => {
            if (data.error) {
                showError(data.error);
                loginBtn.disabled = false;
                loginBtn.textContent = "Login to AWS";
                return;
            }
            
            if (data.status === "success") {
                loginStatus.className = "status-message status-success";
                loginStatus.textContent = "✅ " + data.message;
                
                // Store services list
                services = data.services || [];
                
                // Store account information
                storedCredentials.accountName = data.account_name || "N/A";
                storedCredentials.accountId = data.account_id || "N/A";
                
                // Move to step 2 after a short delay
                setTimeout(() => {
                    step1.style.display = "none";
                    step2.style.display = "block";
                    
                    // Display account information
                    const accountInfo = document.getElementById("account-info");
                    const accountNameSpan = document.getElementById("account-name");
                    const accountIdSpan = document.getElementById("account-id");
                    
                    if (accountInfo && accountNameSpan && accountIdSpan) {
                        accountNameSpan.textContent = storedCredentials.accountName;
                        accountIdSpan.textContent = storedCredentials.accountId;
                        accountInfo.style.display = "block";
                    }
                    
                    startInventoryCollection();
                }, 1000);
            } else {
                showError(data.message || "Login failed");
                loginBtn.disabled = false;
                loginBtn.textContent = "Login to AWS";
            }
        })
        .catch(error => {
            showError("Error connecting to server: " + error.message);
            loginBtn.disabled = false;
            loginBtn.textContent = "Login to AWS";
            console.error("Error:", error);
        });
    });

    // Step 2: Start inventory collection
    function startInventoryCollection() {
        const formData = new FormData();
        formData.append("login_method", storedCredentials.loginMethod);
        formData.append("region", storedCredentials.region);
        
        if (storedCredentials.loginMethod === 'sso') {
            // SSO Profile from wizard
            formData.append("profile_name", storedCredentials.profileName);
        } else if (storedCredentials.loginMethod === 'sso-temp') {
            // SSO Temporary Credentials
            formData.append("sso_access_key", storedCredentials.ssoAccessKey);
            formData.append("sso_secret_key", storedCredentials.ssoSecretKey);
            formData.append("sso_session_token", storedCredentials.ssoSessionToken);
        } else {
            // Traditional credentials
            formData.append("access_key", storedCredentials.accessKey);
            formData.append("secret_key", storedCredentials.secretKey);
        }

        // Render services list
        renderServicesList(services);

        fetch("/fetch_inventory", {
            method: "POST",
            body: formData
        })
        .then(response => response.json())
        .then(data => {
            if (data.error) {
                showError(data.error);
                return;
            }
            
            if (data.job_id) {
                currentJobId = data.job_id;
                progressBarContainer.style.display = "block";
                startStatusPolling(currentJobId);
            } else {
                showError("Unexpected response from server");
            }
        })
        .catch(error => {
            showError("Error starting inventory collection: " + error.message);
            console.error("Error:", error);
        });
    }

    // Render services list
    function renderServicesList(servicesList) {
        servicesList.innerHTML = "";
        services.forEach(service => {
            const serviceItem = document.createElement("div");
            serviceItem.className = "service-item";
            serviceItem.id = `service-${service}`;
            serviceItem.innerHTML = `
                <span class="service-icon" id="icon-${service}">⏳</span>
                <span class="service-name">${formatServiceName(service)}</span>
                <span class="service-status" id="status-${service}">Pending</span>
            `;
            servicesList.appendChild(serviceItem);
        });
    }

    // Format service name for display
    function formatServiceName(service) {
        return service.replace(/_/g, " ").replace(/\b\w/g, l => l.toUpperCase());
    }

    // Start polling for status updates
    function startStatusPolling(jobId) {
        if (statusCheckInterval) {
            clearInterval(statusCheckInterval);
        }

        statusCheckInterval = setInterval(() => {
            fetch(`/check_status/${jobId}`)
                .then(response => response.json())
                .then(data => {
                    if (data.error) {
                        clearInterval(statusCheckInterval);
                        showError(data.error);
                        return;
                    }

                    // Update service statuses
                    if (data.services) {
                        updateServiceStatuses(data.services);
                    }

                    // Update progress bar
                    if (data.completed_services !== undefined && data.total_services) {
                        const progress = (data.completed_services / data.total_services) * 100;
                        progressFill.style.width = progress + "%";
                        progressText.textContent = `${data.completed_services}/${data.total_services} Services Completed (${Math.round(progress)}%)`;
                    }

                    // Check if all completed
                    if (data.status === "completed") {
                        clearInterval(statusCheckInterval);
                        setTimeout(() => {
                            step2.style.display = "none";
                            step3.style.display = "block";
                            
                            // Set download links
                            document.getElementById("download-excel").href = `/download/${jobId}/excel`;
                            document.getElementById("download-json").href = `/download/${jobId}/json`;
                            document.getElementById("download-html").href = `/download/${jobId}/html`;
                        }, 500);
                    } else if (data.status === "error") {
                        clearInterval(statusCheckInterval);
                        showError(data.error || "An error occurred while generating the report");
                    }
                })
                .catch(error => {
                    clearInterval(statusCheckInterval);
                    showError("Error checking status: " + error.message);
                    console.error("Error:", error);
                });
        }, 2000);
    }

    // Update individual service status
    function updateServiceStatuses(servicesStatus) {
        Object.keys(servicesStatus).forEach(service => {
            const status = servicesStatus[service];
            const iconElement = document.getElementById(`icon-${service}`);
            const statusElement = document.getElementById(`status-${service}`);
            const serviceItem = document.getElementById(`service-${service}`);

            if (status === "completed") {
                if (iconElement) iconElement.textContent = "✅";
                if (statusElement) statusElement.textContent = "Completed";
                if (serviceItem) serviceItem.className = "service-item completed";
            } else if (status === "processing") {
                if (iconElement) iconElement.textContent = "🔄";
                if (statusElement) statusElement.textContent = "Processing...";
                if (serviceItem) serviceItem.className = "service-item processing";
            } else {
                if (iconElement) iconElement.textContent = "⏳";
                if (statusElement) statusElement.textContent = "Pending";
                if (serviceItem) serviceItem.className = "service-item";
            }
        });
    }

    // Show error message
    function showError(message) {
        errorContainer.style.display = "block";
        errorMessage.textContent = message;
        setTimeout(() => {
            errorContainer.style.display = "none";
        }, 5000);
    }

    // New report button
    newReportBtn.addEventListener("click", function() {
        // Reset everything
        step1.style.display = "block";
        step2.style.display = "none";
        step3.style.display = "none";
        errorContainer.style.display = "none";
        credentialsForm.reset();
        loginBtn.disabled = false;
        loginBtn.textContent = "Login to AWS";
        // Reset login method toggle
        if (typeof toggleLoginMethod === 'function') {
            toggleLoginMethod();
        }
        loginStatus.style.display = "none";
        currentJobId = null;
        if (statusCheckInterval) {
            clearInterval(statusCheckInterval);
        }
    });
});
