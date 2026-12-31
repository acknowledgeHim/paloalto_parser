"""
PCI DSS v4.0.1 Requirement Descriptions, Applicability Rationale,
and Objective/Guidance — shared by all platform analyzers for the
PCI DSS Detail sheet.
"""

PCI_REQ: dict[str, dict[str, str]] = {
    # ── Requirement 1: Install and Maintain Network Security Controls ──────
    "1.1.1": {
        "desc": "All security policies and operational procedures for Requirement 1 are documented, kept up to date, in use, and known to all affected parties",
        "why": "Network security controls (firewalls, routers, switches) are the first line of defense protecting cardholder data. When a device configuration deviates from documented policies — such as missing access rules, weak authentication, or improper segmentation — it indicates that formal security policies and procedures governing these controls are either missing, outdated, or not being followed. This directly undermines the organization's ability to consistently protect the CDE perimeter.",
        "guidance": "Maintain written, formally approved policies and operational procedures that specify how network security controls are configured, monitored, and maintained. Ensure all personnel responsible for firewall/router/switch management are trained on these procedures and that the documentation is reviewed and updated at least annually or upon significant changes.",
    },
    "1.1.2": {
        "desc": "Roles and responsibilities for performing activities in Requirement 1 are documented, assigned, and understood",
        "why": "Misconfigured network security controls often result from unclear ownership. When no one is specifically assigned responsibility for maintaining firewall rules, reviewing ACLs, or ensuring proper network segmentation, configuration drift occurs. This finding indicates that the device configuration shows evidence of inadequate oversight — missing reviews, stale rules, or inconsistent policies — suggesting that roles for managing these controls have not been properly assigned.",
        "guidance": "Document and assign specific roles and responsibilities for all activities related to managing network security controls. Ensure personnel acknowledge their responsibilities and have the authority, tools, and training to fulfill them. This includes configuration management, rule review, change control, and incident response for network security devices.",
    },
    "1.2.1": {
        "desc": "Configuration standards for NSC rulesets are defined, implemented, and maintained",
        "why": "Firewall and router/switch rulesets must follow documented configuration standards. When a device shows misconfigured access control lists (ACLs), overly permissive rules, missing deny-all defaults, or inconsistent rule ordering, it means the device does not conform to established configuration standards — or that standards were never defined. Each rule that does not follow a standard increases the risk of unauthorized access to the cardholder data environment.",
        "guidance": "Define configuration standards for all network security control rulesets that specify default deny-all, minimum necessary access, rule review frequency, and change management procedures. Implement these standards consistently across all firewalls, routers, and switches, and validate compliance at least every six months through formal rule reviews.",
    },
    "1.2.2": {
        "desc": "All changes to network connections and to configurations of NSCs are approved and managed in accordance with the change control process",
        "why": "Unauthorized or uncontrolled changes to network security configurations are a leading cause of security breaches. When device configurations show rules or settings that deviate from baseline hardening standards without evidence of formal change control, it indicates that changes are being made outside of an approved process, increasing the risk of introducing vulnerabilities or exposing cardholder data.",
        "guidance": "Implement a formal change control process for all modifications to network security controls and connections. All changes must be documented, risk-assessed, authorized by management, tested, and validated before implementation. Maintain a log of all changes with approval records.",
    },
    "1.2.5": {
        "desc": "All services, protocols, and ports allowed are identified, approved, and have a defined business need",
        "why": "Any allowed service, protocol, or port that is not explicitly justified with a documented business need represents unnecessary attack surface. When device ACLs or firewall policies permit protocols/ports without clear business justification — especially insecure protocols like Telnet, FTP, or HTTP — cardholder data may be exposed to unnecessary risk. Each unexplained open port is a potential entry point for attackers.",
        "guidance": "Maintain an inventory of all allowed services, protocols, and ports with documented business justifications for each. Identify all insecure services and document security features implemented for each one. Review and validate this inventory at least every six months to ensure only necessary traffic is permitted.",
    },
    "1.2.6": {
        "desc": "Security features are defined and implemented for all services, protocols, and ports that are in use and considered to be insecure",
        "why": "Insecure protocols (such as Telnet, SNMPv1/v2, unencrypted syslog, FTP, HTTP for management) transmit data in cleartext, potentially exposing credentials and cardholder data. When a device is configured to use these protocols, additional security features (encryption wrappers, restricted source IPs, strong authentication) must be implemented to mitigate the risk. The absence of such compensating controls means sensitive data is transmitted without protection.",
        "guidance": "For every insecure protocol or service that must remain in use, document the business justification and implement specific security features to reduce risk. These may include restricting source IP addresses, encrypting the communication channel, using strong authentication, or migrating to a secure alternative. Review quarterly.",
    },
    "1.2.7": {
        "desc": "Configurations of NSCs are reviewed at least once every six months to confirm they are relevant and effective",
        "why": "Network security configurations accumulate stale rules, outdated ACL entries, and unnecessary permissions over time. Without regular review, these misconfigurations persist and expand the attack surface around the cardholder data environment. Findings of unused rules, overly broad permissions, or legacy configurations suggest that periodic reviews are either not occurring or not effective.",
        "guidance": "Conduct formal reviews of all NSC configurations at least every six months. Reviews should validate that all rules are still necessary, permissions are appropriately scoped, insecure protocols have been migrated or mitigated, and configurations align with current documented standards. Document review results and remediation actions.",
    },
    "1.3.1": {
        "desc": "Inbound traffic to the CDE is restricted to only that which is necessary, and all other traffic is specifically denied",
        "why": "Unrestricted inbound access to the CDE exposes cardholder data to unauthorized parties. When firewall or ACL rules allow inbound traffic beyond what is strictly necessary — such as overly permissive 'any' source rules, missing implicit deny statements, or broad network ranges — attackers can reach systems that store, process, or transmit cardholder data. Each overly permissive inbound rule is a potential path to a data breach.",
        "guidance": "Configure all NSCs to deny all inbound traffic by default (implicit deny-all) and only permit specific traffic that has a documented and approved business need to access the CDE. All permitted inbound rules must specify source addresses, destination addresses, and service ports as narrowly as possible. Review inbound rules at least every six months.",
    },
    "1.3.2": {
        "desc": "Outbound traffic from the CDE is restricted to only that which is necessary, and all other traffic is specifically denied",
        "why": "Unrestricted outbound traffic from the CDE enables data exfiltration. If a system in the CDE is compromised, overly permissive outbound rules allow an attacker to transmit stolen cardholder data to external servers. Missing outbound filtering, broad egress rules, or the absence of explicit deny-all for outbound traffic increases this risk significantly.",
        "guidance": "Restrict outbound traffic from the CDE to only authorized destinations and services. Implement explicit deny-all as the default outbound policy and create specific allow rules only for documented business needs. Monitor and log denied outbound connections as they may indicate compromise attempts.",
    },
    "1.4.1": {
        "desc": "NSCs are implemented between trusted and untrusted networks",
        "why": "Network security controls must enforce boundaries between trusted internal networks and untrusted external networks (Internet, DMZ, wireless, partner connections). When device configurations show missing or improperly configured segmentation between trust zones — such as interfaces without proper security levels, missing firewall zones, or routes that bypass security controls — the CDE loses its protective boundary, and cardholder data is exposed to untrusted networks.",
        "guidance": "Deploy and properly configure NSCs at every boundary between trusted and untrusted networks. Each NSC must have clearly defined trust zones, explicit security policies, and appropriate filtering rules. Ensure no traffic can bypass these controls through alternate routes, VPN tunnels, or misconfigured interfaces.",
    },
    "1.4.2": {
        "desc": "Inbound traffic from untrusted networks to trusted networks is restricted to communications with system components that are authorized to provide publicly accessible services, protocols, and ports",
        "why": "Only specific, authorized system components should receive traffic from untrusted networks. When firewall rules or ACLs allow inbound connections from untrusted networks to reach systems beyond those providing necessary public-facing services, internal systems (including those in the CDE) are exposed to direct attack from the Internet or other untrusted sources.",
        "guidance": "Restrict all inbound traffic from untrusted networks to only those system components and services that are authorized to be publicly accessible. All other systems must be shielded behind NSCs. Validate that only documented public-facing services are reachable from untrusted networks.",
    },
    "1.4.4": {
        "desc": "System components that store cardholder data are not directly accessible from untrusted networks",
        "why": "Systems storing cardholder data must never be directly accessible from untrusted networks such as the Internet. When firewall rules, NAT configurations, or routing configurations create paths from untrusted networks directly to data-storage systems, an attacker can directly target and compromise the most sensitive assets in the environment.",
        "guidance": "Ensure no direct network path exists from any untrusted network to any system component that stores cardholder data. All access to these systems must traverse at least one DMZ or proxy layer with appropriate security controls. Validate through network diagrams and rule analysis.",
    },
    "1.5.1": {
        "desc": "Security controls are implemented on any computing device that connects to both untrusted networks and the CDE",
        "why": "Devices that bridge untrusted networks and the CDE are high-risk pivot points. When configuration weaknesses exist on such devices — missing hardening, unnecessary services, weak access controls — an attacker who compromises the device gains a direct path into the CDE. This finding indicates the device lacks sufficient security controls for its role as a boundary device.",
        "guidance": "Ensure all devices that connect to both untrusted networks and the CDE are hardened, only run necessary services, employ strong authentication and encryption for management access, and are regularly updated and monitored. Apply personal firewall or equivalent controls where applicable.",
    },

    # ── Requirement 2: Apply Secure Configurations ─────────────────────────
    "2.1.1": {
        "desc": "All security policies and operational procedures for Requirement 2 are documented, kept up to date, in use, and known to all affected parties",
        "why": "Secure configuration baselines require formal policies and procedures. When devices show evidence of default settings, inconsistent hardening, or missing security features, it indicates that documented configuration management policies are either absent or not followed. Without formal procedures, each device may be configured differently, creating inconsistent and unpredictable security posture.",
        "guidance": "Establish and maintain documented policies and operational procedures for secure configuration of all system components. Include baseline configuration standards, hardening procedures, default password change requirements, and ongoing management processes. Train all responsible personnel.",
    },
    "2.2.1": {
        "desc": "Configuration standards are developed, implemented, and maintained for all system components",
        "why": "Every system component must be configured according to documented hardening standards. When device configurations deviate from industry benchmarks (such as CIS Benchmarks) — through missing hardening settings, enabled unnecessary features, weak encryption, or default configurations — it demonstrates that formal configuration standards have not been fully implemented. These deviations create exploitable weaknesses.",
        "guidance": "Develop and maintain configuration/hardening standards for all types of system components based on industry-accepted hardening sources (CIS, NIST, vendor guidance). Standards must address all known security vulnerabilities and be consistent with industry-accepted system hardening practices. Apply these standards before deploying any system to production.",
    },
    "2.2.2": {
        "desc": "Vendor default accounts are managed per the following: if used, the default password is changed; if not used, the account is removed or disabled",
        "why": "Vendor default accounts and passwords are well-known to attackers and are among the first credentials attempted during an attack. When a device retains default usernames, default community strings (such as 'public' or 'private' for SNMP), default enable passwords, or other factory-set credentials, it provides trivial unauthorized access. This is one of the most common and easily exploitable misconfigurations.",
        "guidance": "Change all vendor-supplied default passwords before deployment, including but not limited to: operating system passwords, default security-related parameters, application and service passwords, SNMP community strings, and any other vendor defaults. Remove or disable any default accounts that are not needed.",
    },
    "2.2.4": {
        "desc": "Only necessary services, protocols, daemons, and functions are enabled",
        "why": "Every enabled service, protocol, or daemon expands the attack surface. When device configurations show unnecessary services running (such as CDP/LLDP on external interfaces, unused management protocols, web servers on firewalls, or debugging services), each one is a potential vulnerability that an attacker can exploit. Only services required for the documented business function should be enabled.",
        "guidance": "Disable all unnecessary services, protocols, daemons, and functions on each system component. Document the business justification for each enabled service and implement security features for any service considered insecure but necessary. Regularly audit running services against the approved list.",
    },
    "2.2.5": {
        "desc": "If any insecure services, protocols, or daemons are present, business justification is documented and additional security features are documented and implemented",
        "why": "When insecure protocols or services are found on a device without documented justification or compensating controls, the risk is compounded. Insecure services provide both a vector for credential/data interception and evidence that the organization has not performed the required risk assessment. Each insecure protocol in use without mitigation is a gap that must be closed or formally accepted with documented controls.",
        "guidance": "For each insecure service, protocol, or daemon that must remain: document the business justification, describe the specific security risk, detail the compensating controls implemented, and obtain formal sign-off from management. Migrate to secure alternatives on a defined timeline.",
    },
    "2.2.7": {
        "desc": "All non-console administrative access is encrypted using strong cryptography",
        "why": "Administrative sessions carry privileged credentials and configuration commands. When device management interfaces are accessible over unencrypted protocols (Telnet, HTTP, SNMPv1/v2 for writes, unencrypted API endpoints), credentials and configuration data are transmitted in cleartext, exposable to network sniffing. Any management access that is not encrypted using strong cryptography (SSHv2, HTTPS with TLS 1.2+, SNMPv3) is a critical vulnerability.",
        "guidance": "Encrypt all non-console administrative access using strong cryptography. Use SSHv2 instead of Telnet, HTTPS instead of HTTP, SNMPv3 instead of v1/v2 for write access, and TLS 1.2 or higher for all management interfaces. Disable all unencrypted management protocols. Configure strong cipher suites and reject weak algorithms.",
    },

    # ── Requirement 3: Protect Stored Account Data ─────────────────────────
    "3.3.2": {
        "desc": "Sensitive authentication data (SAD) is not stored after authorization, even if encrypted",
        "why": "Sensitive authentication data (full track data, CVV2, PINs) must never be retained after the authorization process completes. If network device configurations or logs could contain or transmit SAD — for example through deep packet inspection logging, session mirroring, or verbose debug logs — it creates an unauthorized storage location for this highly sensitive data.",
        "guidance": "Ensure no network device is configured to capture, store, or log sensitive authentication data after authorization. Review logging configurations, packet capture settings, and debug output to verify SAD is not inadvertently retained anywhere.",
    },
    "3.5.1": {
        "desc": "PAN is rendered unreadable anywhere it is stored",
        "why": "Primary Account Numbers (PANs) must be rendered unreadable using strong cryptographic methods wherever stored. If network device configurations, logs, or caches could contain PANs in cleartext — through logging of transaction data, debug output, or configuration files — cardholder data is exposed without adequate protection.",
        "guidance": "Verify that no network device stores PAN in cleartext in any form — configuration files, logs, cache, debug output, or packet captures. Implement cryptographic controls (tokenization, truncation, hashing, or encryption) for any necessary PAN storage.",
    },

    # ── Requirement 4: Protect Cardholder Data with Strong Cryptography ────
    "4.2.1": {
        "desc": "Strong cryptography and security protocols are implemented to safeguard PAN during transmission over open, public networks",
        "why": "Cardholder data transmitted across open or public networks must be protected with strong encryption. When network devices are configured with weak encryption algorithms (DES, 3DES, RC4, MD5-only authentication), expired or self-signed certificates, SSL/early TLS, or no encryption on VPN tunnels carrying cardholder data, the transmitted data is vulnerable to interception and decryption by attackers.",
        "guidance": "Implement TLS 1.2 or higher, or IPSec with strong cipher suites (AES-256, SHA-256+) for all transmission of cardholder data over open/public networks. Disable all weak cipher suites and protocols. Use valid, properly managed certificates. Configure IKEv2 with strong Phase 1 and Phase 2 proposals for VPN tunnels.",
    },
    "4.2.1.1": {
        "desc": "An inventory of the entity's trusted keys and certificates used to protect PAN during transmission is maintained",
        "why": "Without proper inventory and management of encryption keys and certificates, cryptographic protections can fail silently. Expired certificates, weak key lengths, or untracked key material on network devices represents a gap in the organization's ability to ensure consistent encryption of cardholder data in transit.",
        "guidance": "Maintain a complete inventory of all trusted keys and certificates used on network devices to protect PAN during transmission. Include expiration dates, key lengths, associated services, and responsible personnel. Review the inventory at least annually.",
    },

    # ── Requirement 5: Protect All Systems Against Malware ─────────────────
    "5.2.1": {
        "desc": "An anti-malware solution is deployed on all system components except for those determined to be not at risk",
        "why": "While traditional anti-malware may not apply directly to network devices, the absence of intrusion prevention, threat detection, or integrity monitoring on a device that processes or transmits cardholder data means malicious traffic may pass through unchecked. Network devices should implement available security features such as IPS, threat intelligence feeds, and configuration integrity checks.",
        "guidance": "Evaluate each network device for applicable anti-malware or threat detection capabilities. Enable IPS/IDS features where available. Implement integrity monitoring for device configurations. Document any device determined to be not at risk for malware with a formal risk assessment.",
    },

    # ── Requirement 6: Develop and Maintain Secure Systems ─────────────────
    "6.3": {
        "desc": "Security vulnerabilities are identified and addressed",
        "why": "Network devices running outdated firmware or software with known vulnerabilities are a direct risk to the CDE. When a device is not running current, patched software, known exploits may be used to compromise the device and gain access to the cardholder data environment. Timely patching is essential to maintain the security posture of all system components.",
        "guidance": "Establish a process to identify and address security vulnerabilities in all system components, including network devices. Install vendor-supplied security patches within one month of release for critical vulnerabilities. Maintain a vulnerability management program with regular scanning and patch tracking.",
    },
    "6.3.3": {
        "desc": "All system components are protected from known vulnerabilities by installing applicable security patches/updates",
        "why": "Devices running firmware with known, unpatched vulnerabilities represent an immediate risk. Each known vulnerability that remains unpatched is a documented attack vector that an adversary can exploit. The finding indicates the device is not running current firmware, which means known security issues have not been addressed.",
        "guidance": "Install critical and high-security patches within one month of release. Install all other applicable security patches within an appropriate timeframe determined by risk ranking. Maintain records of all applied patches and pending patches with target installation dates.",
    },

    # ── Requirement 7: Restrict Access to System Components ────────────────
    "7.1.1": {
        "desc": "All security policies and operational procedures for Requirement 7 are documented, kept up to date, in use, and known to all affected parties",
        "why": "Access to network devices must be governed by formal policies. When device configurations show overly broad administrative access, shared accounts, or uncontrolled privilege levels, it indicates that access control policies are either missing or not enforced. Without documented policies governing who can access and modify network device configurations, unauthorized changes and access are likely.",
        "guidance": "Document and maintain policies and procedures for restricting access to system components and cardholder data. Define access control models, approval processes, and review cycles. Ensure all affected parties are trained on and comply with these policies.",
    },
    "7.2.1": {
        "desc": "An access control model is defined and includes granting access to system components and cardholder data needed for each user's job function",
        "why": "Network devices must implement role-based or attribute-based access control. When configurations show that all administrators have the same privilege level, shared credentials are used, or there is no differentiation between read-only and read-write access, the access control model is insufficient. Users should only have the minimum privileges needed for their specific job functions.",
        "guidance": "Define and implement an access control model that restricts access to the minimum necessary. Configure role-based access control (RBAC) with distinct privilege levels for different administrative functions. Use individual accounts, not shared credentials. Document and approve each user's access level.",
    },
    "7.2.2": {
        "desc": "Access is assigned to users, including privileged users, based on job classification and function",
        "why": "Administrative access to network devices should be assigned based on specific job responsibilities. When device configurations show generic accounts, excessive privilege levels, or accounts without clear role assignments, it means access is not properly aligned with job functions. This increases the risk of unauthorized configuration changes and broadens the blast radius of a compromised account.",
        "guidance": "Assign access to network devices based on individual job classification and function. Implement least privilege — give each user only the access needed for their role. Use named individual accounts with appropriate privilege levels. Regularly review access assignments to ensure they remain aligned with current job functions.",
    },
    "7.2.5": {
        "desc": "All application and system accounts and related access privileges are assigned and managed as follows: access is limited to the minimum necessary, and access is reviewed periodically",
        "why": "System and application accounts on network devices (service accounts, automated process accounts, API keys) must be managed with the same rigor as user accounts. When devices have service accounts with excessive privileges, unused accounts, or accounts with no defined owner or review schedule, these orphaned or over-privileged accounts become attack vectors.",
        "guidance": "Inventory all system and application accounts on network devices. Assign minimum necessary privileges, document the purpose and owner of each account, and review accounts periodically (at least every six months). Disable or remove accounts that are no longer needed.",
    },

    # ── Requirement 8: Identify Users and Authenticate Access ──────────────
    "8.1.1": {
        "desc": "All security policies and operational procedures for Requirement 8 are documented, kept up to date, in use, and known to all affected parties",
        "why": "Authentication policies govern how users identify themselves to network devices. When configurations show weak password requirements, missing authentication servers, or inconsistent authentication methods, it indicates that formal authentication policies are either absent or not being enforced across all network devices.",
        "guidance": "Document and maintain policies and procedures for user identification and authentication on all system components, including network devices. Cover password complexity, authentication methods, account lockout, session management, and multi-factor authentication requirements.",
    },
    "8.2.1": {
        "desc": "All users are assigned a unique ID before access to system components or cardholder data is allowed",
        "why": "Shared accounts or generic usernames (like 'admin' or 'operator') on network devices prevent accountability. When device configurations show shared credentials, default usernames, or lack of individual user accounts, it is impossible to trace actions to specific individuals. This violates the principle of individual accountability required for all access to systems in the CDE.",
        "guidance": "Configure all network devices to require individual user authentication with unique IDs. Implement RADIUS, TACACS+, or equivalent centralized authentication. Eliminate shared/generic/group accounts. Each person with access must have a unique ID.",
    },
    "8.2.2": {
        "desc": "Group, shared, or generic accounts, or other shared authentication credentials are only used when necessary on an exception basis",
        "why": "When network device configurations include shared enable passwords without individual user accounts, group accounts, or generic credentials used for routine access, individual accountability is lost. Any action taken under a shared credential cannot be attributed to a specific person, making security investigation and audit impossible.",
        "guidance": "Eliminate shared/group/generic accounts wherever possible. Where shared credentials are absolutely necessary (e.g., emergency access), document the exception, limit use to emergency situations only, implement additional logging, and require re-authentication before use. Change shared credentials immediately when any user with knowledge of them changes roles or leaves.",
    },
    "8.2.8": {
        "desc": "If a user session has been idle for more than 15 minutes, the user is required to re-authenticate to re-activate the terminal or session",
        "why": "Idle sessions on network devices are a significant risk — an unattended, authenticated session can be used by an unauthorized person to modify device configurations. When session timeout values exceed 15 minutes or are not configured at all, idle administrative sessions remain active indefinitely, providing a window for unauthorized access.",
        "guidance": "Configure all management sessions (console, SSH, HTTPS, VTY lines) to automatically timeout and require re-authentication after no more than 15 minutes of inactivity. This applies to all administrative access methods on the device.",
    },
    "8.3.1": {
        "desc": "All user access to system components for users and administrators is authenticated using at least one authentication factor",
        "why": "Network devices that allow unauthenticated access to any management function present an immediate risk. When configurations show management interfaces without authentication, unprotected console access, or services that bypass authentication, any person with network or physical access can modify the device configuration.",
        "guidance": "Ensure all access to network devices requires authentication. Configure authentication for console, VTY, AUX ports, web interfaces, and API endpoints. No management access path should be accessible without at least one authentication factor.",
    },
    "8.3.4": {
        "desc": "Invalid authentication attempts are limited by locking out the user ID after not more than 10 attempts",
        "why": "Without account lockout on network devices, brute-force password attacks can run indefinitely until a valid credential is found. When configurations lack authentication failure limits, rate limiting, or lockout mechanisms, the device is vulnerable to automated credential-guessing attacks.",
        "guidance": "Configure account lockout after no more than 10 consecutive failed authentication attempts. Set a lockout duration of at least 30 minutes or until an administrator manually unlocks the account. Implement these controls on all authentication methods (console, SSH, HTTPS, VTY).",
    },
    "8.3.5": {
        "desc": "If passwords/passphrases are used as authentication factors, they are set and reset per specific requirements",
        "why": "Weak password management on network devices — such as passwords that never expire, no password history enforcement, or passwords set without change requirements — leaves devices vulnerable to credential compromise. If passwords are compromised and never changed, the attacker retains access indefinitely.",
        "guidance": "Implement password lifecycle management on all network devices. At minimum: set password expiration periods, enforce password history to prevent reuse, require password changes when compromise is suspected, and use strong initial passwords for new accounts.",
    },
    "8.3.6": {
        "desc": "If passwords/passphrases are used as authentication factors, they meet minimum complexity requirements of at least 12 characters containing both numeric and alphabetic characters",
        "why": "Short or simple passwords on network devices can be cracked through brute force or dictionary attacks. When device configurations allow or use passwords shorter than 12 characters, or passwords that lack both numeric and alphabetic characters, the credential strength is insufficient to resist modern attack methods. Weak passwords on network infrastructure devices are especially dangerous because they protect the network's most critical controls.",
        "guidance": "Configure minimum password length of 12 characters with a mix of numeric and alphabetic characters on all network devices. Where the device supports it, also require special characters and enforce complexity checks. Use service passwords with the strongest encryption type available on the platform.",
    },
    "8.3.9": {
        "desc": "If passwords/passphrases are used as the only authentication factor for user access, then passwords/passphrases are changed at least once every 90 days",
        "why": "When network devices rely solely on passwords (without multi-factor authentication), those passwords must be rotated regularly to limit the window of exposure from a compromised credential. If password rotation is not enforced or if the same passwords are used for extended periods, a compromised password provides persistent access.",
        "guidance": "If MFA is not implemented for network device access, enforce password changes at least every 90 days. Configure the device or authentication server to track and enforce password age. Consider implementing MFA to remove this rotation requirement.",
    },

    # ── Requirement 10: Log and Monitor All Access ─────────────────────────
    "10.1.1": {
        "desc": "All security policies and operational procedures for Requirement 10 are documented, kept up to date, in use, and known to all affected parties",
        "why": "Logging and monitoring policies ensure that all access to CDE systems is tracked and reviewable. When device logging is disabled, misconfigured, or incomplete, it indicates that formal audit logging policies are not being followed, leaving the organization unable to detect or investigate security incidents.",
        "guidance": "Document and maintain policies and procedures for logging and monitoring all access to network resources and cardholder data. Specify what events must be logged, log retention periods, review frequencies, and alert thresholds. Ensure all responsible personnel are trained.",
    },
    "10.2.1": {
        "desc": "Audit logs are enabled and active for all system components and cardholder data",
        "why": "Comprehensive audit logging on network devices is essential for detecting unauthorized access and investigating security incidents. When device configurations show disabled logging, missing syslog destinations, or incomplete logging coverage, security-relevant events go unrecorded, making breach detection and forensic analysis impossible.",
        "guidance": "Enable audit logging on all network devices with logs sent to a centralized, tamper-resistant log server. Configure logging for all security-relevant events including authentication, authorization, configuration changes, and system events. Verify logs are being generated and received.",
    },
    "10.2.1.1": {
        "desc": "Audit logs capture all individual user access to cardholder data",
        "why": "Individual user actions on network devices that handle cardholder data traffic must be logged. When devices lack individual user accountability in logs (using shared accounts, missing user identification in log entries), it is impossible to determine which specific user performed a particular action.",
        "guidance": "Configure logging to capture the identity of each individual user who accesses or modifies the device configuration. Ensure logs include the user ID, timestamp, event type, success/failure, and affected resources for every administrative action.",
    },
    "10.2.1.2": {
        "desc": "Audit logs capture all actions taken by any individual with administrative access",
        "why": "Administrative actions on network devices — configuration changes, rule modifications, account management — must be fully logged. When configuration audit logging is not enabled or is incomplete, privileged actions go unrecorded, allowing unauthorized changes to go undetected.",
        "guidance": "Enable comprehensive audit logging of all administrative actions on network devices. This includes configuration commands, privilege escalation, account changes, rule modifications, and system management operations. Ensure logs capture command-level detail, not just session events.",
    },
    "10.2.2": {
        "desc": "Audit logs record all types of actions performed by any individual with administrative access, including creation/deletion of objects, modifications, and access to audit logs",
        "why": "Complete audit trails of all administrative actions on network devices are essential. When logging configurations do not capture the full range of administrative activities — including object creation/deletion, configuration modifications, and access to log data — gaps in the audit trail prevent effective monitoring and incident investigation.",
        "guidance": "Configure audit logging to capture all categories of administrative actions: creates, reads, updates, deletes of configuration objects, security rules, user accounts, and access to the audit logs themselves. Use the highest logging level that captures all security-relevant events without excessive noise.",
    },
    "10.3.1": {
        "desc": "Read access to audit logs files is limited to those with a job-related need",
        "why": "If audit logs on network devices are accessible to unauthorized users, those users can review logs to understand security monitoring coverage and plan attacks, or modify/delete logs to cover their tracks. When device configurations allow broad access to logging data without restrictions, the integrity and confidentiality of the audit trail is compromised.",
        "guidance": "Restrict access to audit log data on network devices to only authorized personnel with a documented job-related need. Implement role-based access control to separate log viewing from device administration where possible. Send logs to a centralized server with independent access controls.",
    },
    "10.3.3": {
        "desc": "Audit logs are promptly backed up to a centralized log management system",
        "why": "Logs stored only on the network device itself are vulnerable to deletion or modification if the device is compromised. When syslog forwarding is not configured or log forwarding destinations are not set, audit data can be lost during a device compromise, reboot, or storage overflow, destroying critical forensic evidence.",
        "guidance": "Configure all network devices to forward logs in real-time to a centralized log management system (SIEM, syslog server). Ensure the log destination is a dedicated, hardened server with independent access controls. Verify log delivery regularly.",
    },
    "10.3.4": {
        "desc": "File integrity monitoring or change-detection mechanisms are used on audit logs",
        "why": "Without integrity monitoring, an attacker who gains access to a network device can modify or delete log entries to erase evidence of their activities. When log integrity verification is not implemented, the organization cannot be certain that log data has not been tampered with.",
        "guidance": "Implement file integrity monitoring or change-detection mechanisms for audit log data. Send logs to a write-once or tamper-evident centralized logging system. Use log checksums, digital signatures, or immutable storage to ensure log integrity.",
    },
    "10.4.1": {
        "desc": "Audit logs are reviewed at least once daily to identify anomalies or suspicious activity",
        "why": "Generating logs without reviewing them provides no security benefit. When network device logging is configured but no mechanism exists for regular review — no SIEM alerts, no log analysis, no daily review process — security events go unnoticed, potentially allowing an attacker prolonged access to the environment.",
        "guidance": "Implement automated log review and alerting mechanisms. At minimum, security-relevant events (authentication failures, configuration changes, privilege escalation) should trigger alerts for immediate review. Conduct daily manual review of log summaries. Consider SIEM integration for correlation and anomaly detection.",
    },
    "10.5.1": {
        "desc": "Retain audit log history for at least 12 months, with at least the most recent three months immediately available for analysis",
        "why": "Insufficient log retention on network devices means historical evidence may not be available when a breach is discovered — which often occurs months after the initial compromise. When log retention periods are too short or logs are only stored on the device with limited capacity, critical forensic data is lost.",
        "guidance": "Configure log forwarding to a centralized system that retains at least 12 months of audit log history. Ensure the most recent three months of logs are immediately available for analysis without restoration from backups. Set appropriate device log buffer sizes and rotation policies.",
    },
    "10.6.1": {
        "desc": "System clocks and time are synchronized using time-synchronization technology and kept accurate",
        "why": "Accurate time synchronization is critical for correlating log entries across multiple systems during incident investigation. When NTP is not configured, uses insecure settings, or references unreliable time sources, log timestamps become unreliable, making it impossible to establish accurate timelines during forensic analysis.",
        "guidance": "Configure all network devices to synchronize time using NTP with at least two reliable time sources. Use NTP authentication where supported. Ensure time zone settings are consistent across all devices. Verify synchronization status regularly.",
    },
    "10.6.2": {
        "desc": "Systems are configured to the correct and consistent time",
        "why": "Inconsistent or incorrect time settings across network devices undermine the entire logging and monitoring infrastructure. When devices have incorrect time zones, unsynchronized clocks, or time drift, correlating events across multiple devices during incident response becomes unreliable or impossible.",
        "guidance": "Ensure all network devices are configured with the correct time zone and are synchronized to a consistent, reliable time source. Implement NTP with authentication. Monitor for time drift and alert on synchronization failures.",
    },
    "10.6.3": {
        "desc": "Time synchronization settings and data are protected",
        "why": "If an attacker can manipulate a network device's time source, they can alter the perceived timing of events in logs, potentially hiding malicious activity or creating false timelines. When NTP configurations lack authentication, use untrusted sources, or are accessible to unauthorized modification, the integrity of all timestamp-dependent security controls is compromised.",
        "guidance": "Configure NTP with authentication (MD5 or SHA keys) to prevent time source spoofing. Restrict NTP access to authorized time servers only. Protect NTP configuration from unauthorized modification. Use internal time servers where possible to reduce dependency on external sources.",
    },

    # ── Requirement 11: Test Security of Systems and Networks Regularly ─────
    "11.4.1": {
        "desc": "Intrusion-detection and/or intrusion-prevention techniques are used to detect and/or prevent intrusions into the network",
        "why": "Network intrusion detection and prevention (IDS/IPS) is essential for identifying active attacks against the CDE. When network devices capable of IDS/IPS functionality have these features disabled, misconfigured, or running outdated signatures, the organization loses its ability to detect known attack patterns in real-time.",
        "guidance": "Enable and properly configure IDS/IPS capabilities on all network devices that support them, particularly at CDE boundaries. Keep signatures updated. Configure alerting for detected intrusion attempts. Monitor IDS/IPS logs and alerts as part of daily log review.",
    },
    "11.5.1": {
        "desc": "Intrusion-detection and/or intrusion-prevention techniques detect, alert on/prevent, and address covert malware communication channels",
        "why": "Advanced attacks use covert channels (DNS tunneling, encrypted C2 traffic, protocol abuse) to exfiltrate cardholder data. When network device configurations lack advanced threat detection capabilities or have not enabled available features to detect unusual traffic patterns, covert exfiltration channels may go undetected.",
        "guidance": "Configure network security devices to detect and alert on anomalous traffic patterns that may indicate covert communication channels. Enable deep packet inspection, DNS monitoring, and behavioral analysis features where available. Implement egress filtering to restrict unauthorized outbound communications.",
    },

    # ── Requirement 12: Support Information Security with Policies ──────────
    "12.3.1": {
        "desc": "Each PCI DSS requirement that provides flexibility for how frequently it is performed is supported by a targeted risk analysis",
        "why": "When device configurations show deviations from standard hardening practices and no documented risk analysis supports the deviation, the organization is not meeting the requirement for formal risk-based decision-making. Any configuration that deviates from PCI DSS prescriptive guidance must be backed by a documented targeted risk analysis.",
        "guidance": "Conduct and document targeted risk analyses for any PCI DSS requirement where the organization exercises flexibility in implementation or frequency. Include: identified threats, likelihood and impact, compensating controls, and formal acceptance by management.",
    },
    "12.6.1": {
        "desc": "A formal security awareness program is implemented to make all personnel aware of the entity's information security policy and procedures",
        "why": "Misconfigured devices often result from human error by personnel who lack adequate security training. When configurations show patterns of insecure practices (weak passwords, unnecessary services, missing logging), it may indicate that the personnel managing these devices have not received proper security awareness training.",
        "guidance": "Implement a formal security awareness program that covers all aspects of network security management, including secure configuration practices, password management, change control, and incident response. Provide role-specific training for network administrators.",
    },
}
